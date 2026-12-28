# Ölçüm dökümü · b5fbe88

Bu tablo başlangıç ölçümüdür. [Güncel döküm](olcumler-sonrasi.md)

Backend süreleri profil koşusundaki üç pytest aşamasının toplamıdır. PG ve Redis fixture bağımlılığına göre ayrıldı. ASGI sütunu, PG veya Redis fixture’ı olmadan request_api veya service_calls kullanan vakaları ve kendi ASGI istemcisini kuran health testini gösterir. Frontend için ilk npm test koşusunun vaka süreleri kullanıldı.

| Dosya | İşlev | Vaka | PG | Redis | ASGI | Yerel | Hazırlık (s) | Test (s) | Temizlik (s) | Toplam (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| account_auth | 5 | 6 | 6 | 0 | 0 | 0 | 0.128 | 3.813 | 0.007 | 3.949 |
| admin_panel | 6 | 7 | 5 | 0 | 2 | 0 | 0.705 | 1.980 | 0.005 | 2.690 |
| assistant_contract | 84 | 325 | 303 | 0 | 20 | 2 | 0.535 | 11.078 | 0.230 | 11.843 |
| assistant_rate_limit | 6 | 7 | 0 | 3 | 4 | 0 | 0.007 | 1.327 | 0.005 | 1.339 |
| db | 1 | 1 | 0 | 0 | 0 | 1 | 0.001 | 0.002 | 0.000 | 0.002 |
| editor_management | 7 | 7 | 7 | 0 | 0 | 0 | 1.557 | 2.888 | 0.005 | 4.450 |
| health | 1 | 1 | 0 | 0 | 1 | 0 | 0.000 | 0.006 | 0.000 | 0.007 |
| hosted_rag | 46 | 143 | 103 | 0 | 0 | 40 | 0.189 | 6.947 | 0.083 | 7.220 |
| multi_review | 6 | 6 | 6 | 0 | 0 | 0 | 4.628 | 2.045 | 0.006 | 6.679 |
| photo_storage | 3 | 3 | 0 | 0 | 0 | 3 | 0.002 | 0.003 | 0.001 | 0.006 |
| place_migration | 4 | 4 | 4 | 0 | 0 | 0 | 0.005 | 2.909 | 0.008 | 2.922 |
| places | 11 | 48 | 44 | 0 | 4 | 0 | 0.066 | 2.687 | 0.028 | 2.782 |
| public_seo | 3 | 3 | 3 | 0 | 0 | 0 | 2.793 | 1.073 | 0.002 | 3.868 |
| rag_backfill | 8 | 8 | 8 | 0 | 0 | 0 | 0.071 | 0.975 | 0.006 | 1.051 |
| security | 4 | 4 | 0 | 0 | 4 | 0 | 0.002 | 0.502 | 0.001 | 0.505 |
| semantic_search | 11 | 18 | 10 | 0 | 0 | 8 | 0.016 | 1.104 | 0.016 | 1.136 |
| venue_display_controls | 5 | 20 | 20 | 0 | 0 | 0 | 0.032 | 1.870 | 0.013 | 1.915 |
| venue_scores | 7 | 22 | 15 | 0 | 0 | 7 | 0.026 | 1.862 | 0.013 | 1.901 |
| venue_workflow | 9 | 9 | 9 | 0 | 0 | 0 | 6.919 | 2.488 | 0.011 | 9.419 |

| Frontend | Vaka | Süre toplamı (ms) |
|---|---:|---:|
| analytics.test.mjs | 4 | 3.681 |
| client-seo.test.mjs | 3 | 3.696 |
| seo.test.mjs | 10 | 131.685 |
| static.test.mjs | 5 | 32.471 |

## Backend dosya kapsamı

| Dosya | Satır | Dal | Eksik satırlar |
|---|---:|---:|---|
| app/admin_password.py | 0/11 | 0/6 | 1, 3, 6, 7, 8, 9, 10, 11, 12, 15, 16 |
| app/assistant/catalogue.py | 112/117 | 47/52 | 79, 105, 107, 132, 158 |
| app/assistant/context.py | 393/406 | 181/196 | 179, 215, 277, 429, 530, 531, 535, 536, 564, 575, 576, 596, 601 |
| app/assistant/generation.py | 88/92 | 23/24 | 54, 55, 56, 130 |
| app/assistant/intent.py | 89/97 | 20/28 | 80, 94, 95, 133, 145, 147, 158, 164 |
| app/assistant/preferences.py | 204/213 | 68/78 | 162, 168, 215, 228, 229, 230, 231, 232, 271 |
| app/assistant/rate_limit.py | 93/104 | 23/36 | 78, 79, 80, 81, 82, 88, 115, 116, 117, 118, 127 |
| app/assistant/router.py | 65/70 | 6/8 | 59, 68, 87, 88, 89 |
| app/assistant/schemas.py | 117/120 | 11/14 | 32, 60, 132 |
| app/assistant/service.py | 733/802 | 355/416 | 109, 115, 116, 135, 144, 145, 146, 147, 148, 160, 200, 207, 208, 209, 241, 242, 258, 338, 355, 357, 358, 359, 360, 369, 370, 371, 435, 436, 487, 511, 522, 593, 663, 666, 669, 691, 697, 721, 739, 769, 822, 828, 829, 830, 931, 981, 982, 983, 984, 994, 995, 1013, 1030, 1042, 1046, 1060, 1063, 1064, 1066, 1074, 1101, 1105, 1116, 1137, 1159, 1165, 1193, 1243, 1277 |
| app/assistant/tools.py | 87/88 | 37/38 | 156 |
| app/attribute_legacy_evaluations.py | 14/24 | 3/4 | 31, 32, 33, 34, 35, 36, 37, 38, 39, 43 |
| app/auth.py | 171/176 | 39/44 | 82, 154, 188, 205, 208 |
| app/categories.py | 38/38 | 8/8 | — |
| app/db.py | 15/15 | 0/0 | — |
| app/editors.py | 61/61 | 10/10 | — |
| app/main.py | 73/75 | 18/20 | 42, 43 |
| app/models.py | 126/126 | 4/4 | — |
| app/photo_storage.py | 125/151 | 25/36 | 36, 40, 42, 54, 77, 78, 79, 86, 87, 94, 95, 130, 131, 133, 134, 139, 143, 144, 145, 149, 156, 157, 159, 161, 162, 170 |
| app/place_queries.py | 27/27 | 16/16 | — |
| app/places.py | 434/452 | 141/154 | 235, 254, 277, 278, 282, 283, 297, 299, 353, 398, 399, 413, 425, 426, 427, 479, 495, 696 |
| app/rag/embeddings.py | 23/23 | 6/6 | — |
| app/rag/factory.py | 9/9 | 0/0 | — |
| app/rag/index_cli.py | 20/53 | 4/12 | 26, 31, 32, 33, 34, 35, 36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 54, 55, 56, 57, 58, 59, 60, 61, 63, 64, 68 |
| app/rag/indexing.py | 156/167 | 44/54 | 82, 87, 91, 117, 127, 132, 182, 199, 209, 247, 248 |
| app/rag/production_pipeline.py | 25/28 | 5/8 | 17, 36, 40 |
| app/rag/providers/embeddings/hosted.py | 44/47 | 11/14 | 20, 49, 59 |
| app/rag/providers/http.py | 43/48 | 12/18 | 25, 27, 47, 53, 62 |
| app/rag/providers/llm/completions.py | 11/12 | 1/2 | 25 |
| app/rag/providers/llm/hosted.py | 37/38 | 13/14 | 40 |
| app/rag/providers/llm/interface.py | 26/26 | 2/2 | — |
| app/rag/repository.py | 127/133 | 20/26 | 250, 252, 280, 282, 284, 286 |
| app/rag/service.py | 17/18 | 3/4 | 14 |
| app/runtime.py | 3/3 | 0/0 | — |
| app/schemas.py | 203/203 | 20/20 | — |
| app/venue_scores.py | 10/10 | 0/0 | — |

## Profildeki en uzun 15 aşama

| Test | Aşama | ms |
|---|---|---:|
| test_account_migration_preserves_legacy_authors_and_guards_downgrade | call | 1186.7 |
| test_migration_preserves_identity_scores_audit_photos_and_chunks | call | 1172.1 |
| test_display_migration_preserves_legacy_and_guards_downgrade | call | 1135.0 |
| test_redis_window_expires_without_blocked_requests_charging_global_quota | call | 1085.4 |
| test_score_migration_round_trip_and_data_loss_guard | call | 1045.1 |
| test_foundation_data_is_preserved_and_can_be_published | call | 1032.8 |
| test_payload_cannot_set_audit_or_status_and_inactive_editor_stays_blocked | setup | 1008.3 |
| test_admin_reads_creator_and_updater_display_names | setup | 1002.5 |
| test_submission_approval_rejection_and_public_boundary | setup | 965.9 |
| test_admin_audit_names_are_null_when_blank_or_unavailable | setup | 955.7 |
| test_sitemap_tracks_each_public_evaluation | setup | 950.6 |
| test_publish_two_independent_reviews | setup | 946.6 |
| test_editor_ownership_and_audit_scope | setup | 946.4 |
| test_multipart_and_managed_photos_follow_owner_and_public_scope | setup | 943.3 |
| test_only_published_venues_are_indexed_and_retrieved | setup | 942.9 |

## Normal koşuda en uzun 30 aşama

~~~text
1.10s call     tests/test_venue_display_controls.py::test_display_migration_preserves_legacy_and_guards_downgrade
1.08s call     tests/test_multi_review.py::test_migration_preserves_identity_scores_audit_photos_and_chunks
1.07s call     tests/test_assistant_rate_limit.py::test_redis_window_expires_without_blocked_requests_charging_global_quota
1.05s call     tests/test_semantic_search.py::test_rag_migration_preserves_historical_chunks_and_enforces_source
1.01s call     tests/test_account_auth.py::test_account_migration_preserves_legacy_authors_and_guards_downgrade
1.00s setup    tests/test_multi_review.py::test_editor_cannot_discover_or_reuse_another_private_venue
0.99s setup    tests/test_public_seo.py::test_sitemap_tracks_each_public_evaluation
0.97s setup    tests/test_venue_workflow.py::test_multipart_and_managed_photos_follow_owner_and_public_scope
0.97s setup    tests/test_venue_workflow.py::test_admin_audit_names_are_null_when_blank_or_unavailable
0.96s call     tests/test_place_migration.py::test_foundation_data_is_preserved_and_can_be_published
0.96s setup    tests/test_venue_workflow.py::test_admin_reads_creator_and_updater_display_names
0.96s setup    tests/test_venue_workflow.py::test_payload_cannot_set_audit_or_status_and_inactive_editor_stays_blocked
0.95s setup    tests/test_venue_workflow.py::test_only_published_venues_are_indexed_and_retrieved
0.94s setup    tests/test_venue_workflow.py::test_submission_approval_rejection_and_public_boundary
0.94s setup    tests/test_venue_workflow.py::test_editor_ownership_and_audit_scope
0.94s setup    tests/test_multi_review.py::test_publish_two_independent_reviews
0.92s setup    tests/test_multi_review.py::test_candidate_normalization_and_branch_boundaries
0.92s setup    tests/test_public_seo.py::test_public_thumbnail_revalidates_visibility
0.91s setup    tests/test_public_seo.py::test_catalogue_groups_before_city_and_score_filters
0.89s setup    tests/test_multi_review.py::test_downgrade_refuses_to_drop_shared_venue
0.89s call     tests/test_editor_management.py::test_deactivation_revokes_all_old_sessions_even_after_reactivation
0.88s setup    tests/test_multi_review.py::test_managed_upload_belongs_to_the_attached_review
0.80s call     tests/test_venue_scores.py::test_score_migration_round_trip_and_data_loss_guard
0.77s call     tests/test_account_auth.py::test_invalid_and_inactive_credentials_get_same_response
0.70s call     tests/test_venue_workflow.py::test_workflow_migration_preserves_existing_status_and_guards_downgrade
0.70s call     tests/test_place_migration.py::test_half_step_migration_preserves_ratings
0.61s call     tests/test_account_auth.py::test_database_email_takes_precedence_over_existing_environment_identity
0.58s call     tests/test_place_migration.py::test_admin_migration_rejects_downgrade_with_custom_photo_order
0.54s call     tests/test_place_migration.py::test_admin_migration_preserves_public_status_and_photo_order
0.52s call     tests/test_public_seo.py::test_public_thumbnail_revalidates_visibility
============================= 642 passed in 51.82s =============================
~~~
