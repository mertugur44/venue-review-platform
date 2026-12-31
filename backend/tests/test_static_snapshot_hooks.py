import json
import time
from io import BytesIO

import httpx
from PIL import ExifTags, Image
from sqlalchemy.orm import Session

from app import deploy_hook, photo_storage
from app.places import page_one_snapshot_fingerprint
from test_venue_workflow import MANAGE, PAYLOAD, PUBLIC, actor, change, create


def png_bytes(width=1200, height=900, color="red") -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), color).save(buf, "PNG")
    return buf.getvalue()


def test_thumbnail_rendering_reencodes_small_images_strips_exif_and_caps_height():
    small = Image.new("RGB", (280, 210))
    for y in range(210):
        for x in range(280):
            small.putpixel((x, y), ((x * 3) % 256, (y * 5) % 256, (x + y) % 256))
    exif = Image.Exif()
    exif[ExifTags.Base.Artist] = "Private"
    original_buf = BytesIO()
    small.save(original_buf, format="WEBP", quality=88, exif=exif)
    original_bytes = original_buf.getvalue()

    rendered = photo_storage._render_thumbnail_bytes(original_bytes, 480)
    assert rendered != original_bytes
    with Image.open(BytesIO(rendered)) as out:
        assert out.format == "WEBP"
        assert out.size == (280, 210)
        assert not out.getexif()

    tall_buf = BytesIO()
    Image.new("RGB", (320, 2000), "purple").save(tall_buf, format="WEBP", quality=88)
    rendered_tall = photo_storage._render_thumbnail_bytes(tall_buf.getvalue(), 320)
    with Image.open(BytesIO(rendered_tall)) as out:
        assert out.format == "WEBP"
        assert out.width <= 320
        assert out.height <= 320 * photo_storage.THUMBNAIL_MAX_HEIGHT_MULTIPLIER


def test_deploy_hook_deduplicates_debounces_and_logs_manual_recovery_on_failure(monkeypatch, caplog):
    deploy_hook.reset_deploy_hook_state()
    calls = []

    def fake_post(url, **kwargs):
        calls.append(url)
        return httpx.Response(503 if len(calls) == 1 else 200)

    monkeypatch.setattr(deploy_hook.httpx, "post", fake_post)
    try:
        monkeypatch.delenv("RENDER_FRONTEND_DEPLOY_HOOK_URL", raising=False)
        assert deploy_hook.trigger_frontend_deploy("fp-1", "unset") is False

        monkeypatch.setenv("RENDER_FRONTEND_DEPLOY_HOOK_URL", "http://insecure.example/hook")
        assert deploy_hook.trigger_frontend_deploy("fp-1", "insecure") is False

        monkeypatch.setenv("RENDER_FRONTEND_DEPLOY_HOOK_URL", "https://api.render.com/deploy/srv-secret?key=xyz")
        monkeypatch.setenv("RENDER_FRONTEND_DEPLOY_HOOK_MIN_INTERVAL_SECONDS", "0.15")

        # First call hits simulated 503 and logs explicit manual recovery guidance without leaking hook URL.
        with caplog.at_level("ERROR", logger="app.deploy_hook"):
            assert deploy_hook.trigger_frontend_deploy("fp-1", "publish") is True
            deadline = time.monotonic() + 2.0
            while len(calls) < 1 and time.monotonic() < deadline:
                time.sleep(0.02)
            time.sleep(0.05)
        assert len(calls) == 1
        assert "manual Render Static Site deploy" in caplog.text
        assert "srv-secret" not in caplog.text

        # Burst within cooldown coalesces to one trailing call on the latest fingerprint.
        assert deploy_hook.trigger_frontend_deploy("fp-2", "edit-a") is True
        assert deploy_hook.trigger_frontend_deploy("fp-3", "edit-b") is True
        deadline = time.monotonic() + 2.0
        while len(calls) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        time.sleep(0.05)
        assert len(calls) == 2

        # Identical already-sent fingerprint is deduplicated (zero extra builds).
        assert deploy_hook.trigger_frontend_deploy("fp-3", "noop") is False
        assert len(calls) == 2
    finally:
        deploy_hook.reset_deploy_hook_state()


def test_page_one_snapshot_fingerprint_excludes_reviews_and_respects_publication_boundaries(
    db_api, postgres_connection, actor, tmp_path, monkeypatch,
):
    monkeypatch.setenv("PHOTO_STORAGE_BACKEND", "local")
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))
    triggered = []
    monkeypatch.setattr(
        "app.places.trigger_frontend_deploy",
        lambda fp, reason: triggered.append((fp, reason)) or True,
    )

    _, admin = actor("admin", role="admin")
    _, editor = actor("first")

    # 1. Draft and pending_review writes must NOT expose photos or trigger deploy hook.
    draft_resp = db_api(
        "POST", f"{MANAGE}/editor", headers=editor,
        data={"place": json.dumps(PAYLOAD | {"status": "draft", "photos": [{"upload_index": 0}]})},
        files={"files": ("draft.png", png_bytes(), "image/png")},
    )
    assert draft_resp.status_code == 201
    draft = draft_resp.json()
    photo_path = f"{PUBLIC}/{draft['id']}/photos/{draft['photos'][0]['id']}"
    assert db_api("GET", photo_path + "?width=480").status_code == 404
    assert triggered == []

    pending = change(db_api, draft, editor, action="submit").json()
    assert db_api("GET", photo_path + "?width=480").status_code == 404
    assert triggered == []

    # 2. Admin approval exposes public resized photo and triggers deploy hook.
    approved = change(db_api, pending, admin, action="approve").json()
    assert db_api("GET", photo_path + "?width=480").status_code == 200
    assert len(triggered) == 1
    fp_approved = triggered[-1][0]

    # 3. Editing review text, pros, cons, or address does NOT change the minimal page-1 snapshot fingerprint.
    edited_review = change(
        db_api,
        approved,
        admin,
        payload={"short_review": "Gizli taslak değil ama statik snapshot dışında", "pros": "Hızlı", "cons": "Dar"},
    ).json()
    with Session(postgres_connection, join_transaction_mode="create_savepoint") as db:
        assert page_one_snapshot_fingerprint(db) == fp_approved

    # 4. Editing page-1 card metadata (name) DOES change snapshot fingerprint.
    edited_name = change(db_api, edited_review, admin, payload={"name": "Yeni İsim Kafe"}).json()
    with Session(postgres_connection, join_transaction_mode="create_savepoint") as db:
        fp_renamed = page_one_snapshot_fingerprint(db)
        assert fp_renamed != fp_approved

    # 5. Adding venues up to 14 and editing venue #14 (outside page 1, same city/district/category) keeps fingerprint unchanged.
    extra_places = [
        create(db_api, admin, name=f"Ek Mekan {i:02d}", city="İstanbul", district="Moda", category="Cafe")
        for i in range(1, 14)
    ]
    with Session(postgres_connection, join_transaction_mode="create_savepoint") as db:
        fp_with_14 = page_one_snapshot_fingerprint(db)
    assert change(db_api, extra_places[-1], admin, payload={"name": "Sayfa 2 Değişikliği"}).status_code == 200
    with Session(postgres_connection, join_transaction_mode="create_savepoint") as db:
        assert page_one_snapshot_fingerprint(db) == fp_with_14

    # 6. Unpublishing removes public photo access (404) and changes page-1 fingerprint.
    assert change(db_api, edited_name, admin, payload={"status": "draft"}).status_code == 200
    assert db_api("GET", photo_path + "?width=480").status_code == 404
    with Session(postgres_connection, join_transaction_mode="create_savepoint") as db:
        assert page_one_snapshot_fingerprint(db) != fp_with_14
