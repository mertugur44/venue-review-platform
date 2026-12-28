# Uygulama sonrası ölçüm dökümü · b5fbe88 + QA

Backend süreleri profil koşusundaki üç pytest aşamasının toplamıdır. PG ve Redis fixture bağımlılığına göre ayrıldı. ASGI sütunu, PG veya Redis fixture’ı olmadan request_api veya service_calls kullanan vakaları ve kendi ASGI istemcisini kuran health testini gösterir. Frontend için ilk npm test koşusunun vaka süreleri kullanıldı.

| Dosya | İşlev | Vaka | PG | Redis | ASGI | Yerel | Hazırlık (s) | Test (s) | Temizlik (s) | Toplam (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| account_auth | 7 | 8 | 8 | 0 | 0 | 0 | 0.124 | 3.120 | 0.008 | 3.252 |
| admin_panel | 7 | 8 | 6 | 0 | 2 | 0 | 0.188 | 1.910 | 0.005 | 2.103 |
| assistant_contract | 84 | 325 | 303 | 0 | 20 | 2 | 0.521 | 10.277 | 0.228 | 11.025 |
| assistant_rate_limit | 6 | 7 | 0 | 3 | 4 | 0 | 0.007 | 1.286 | 0.004 | 1.297 |
| concurrent_edits | 2 | 2 | 2 | 0 | 0 | 0 | 0.048 | 0.267 | 0.011 | 0.325 |
| db | 1 | 1 | 0 | 0 | 0 | 1 | 0.000 | 0.001 | 0.000 | 0.002 |
| editor_management | 7 | 7 | 7 | 0 | 0 | 0 | 0.782 | 2.237 | 0.006 | 3.025 |
| health | 1 | 1 | 0 | 0 | 1 | 0 | 0.000 | 0.005 | 0.000 | 0.005 |
| hosted_rag | 46 | 143 | 103 | 0 | 0 | 40 | 0.195 | 6.731 | 0.086 | 7.012 |
| multi_review | 6 | 6 | 6 | 0 | 0 | 0 | 0.011 | 3.170 | 0.005 | 3.186 |
| photo_storage | 8 | 15 | 0 | 0 | 0 | 15 | 0.014 | 0.028 | 0.004 | 0.046 |
| place_migration | 4 | 4 | 4 | 0 | 0 | 0 | 0.005 | 2.931 | 0.007 | 2.943 |
| places | 11 | 48 | 44 | 0 | 4 | 0 | 0.073 | 2.382 | 0.031 | 2.486 |
| public_seo | 3 | 3 | 3 | 0 | 0 | 0 | 0.007 | 2.332 | 0.003 | 2.342 |
| rag_backfill | 8 | 8 | 8 | 0 | 0 | 0 | 0.088 | 1.100 | 0.007 | 1.194 |
| security | 4 | 4 | 0 | 0 | 4 | 0 | 0.002 | 0.563 | 0.002 | 0.567 |
| semantic_search | 11 | 18 | 10 | 0 | 0 | 8 | 0.020 | 1.271 | 0.017 | 1.308 |
| venue_display_controls | 5 | 20 | 20 | 0 | 0 | 0 | 0.045 | 2.215 | 0.017 | 2.276 |
| venue_scores | 7 | 22 | 15 | 0 | 0 | 7 | 0.032 | 2.261 | 0.018 | 2.310 |
| venue_workflow | 9 | 9 | 9 | 0 | 0 | 0 | 0.019 | 5.579 | 0.011 | 5.608 |

| Frontend | Vaka | Süre toplamı (ms) |
|---|---:|---:|
| analytics.test.mjs | 6 | 6.669 |
| api.test.mjs | 5 | 25.685 |
| client-seo.test.mjs | 4 | 1.852 |
| seo.test.mjs | 10 | 127.210 |
| static.test.mjs | 5 | 33.915 |
| fastapi.contract.mjs | 2 | 1052.812 |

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
| app/auth.py | 172/176 | 40/44 | 82, 154, 205, 208 |
| app/categories.py | 38/38 | 8/8 | — |
| app/db.py | 15/15 | 0/0 | — |
| app/editors.py | 61/61 | 10/10 | — |
| app/main.py | 73/75 | 18/20 | 42, 43 |
| app/models.py | 126/126 | 4/4 | — |
| app/photo_storage.py | 144/151 | 34/36 | 54, 77, 78, 79, 86, 87, 149 |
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
| test_display_migration_preserves_legacy_and_guards_downgrade | call | 1332.3 |
| test_foundation_data_is_preserved_and_can_be_published | call | 1180.6 |
| test_redis_window_expires_without_blocked_requests_charging_global_quota | call | 1084.1 |
| test_submission_approval_rejection_and_public_boundary | call | 1075.9 |
| test_rag_migration_preserves_historical_chunks_and_enforces_source | call | 1066.6 |
| test_score_migration_round_trip_and_data_loss_guard | call | 1046.5 |
| test_public_thumbnail_revalidates_visibility | call | 950.7 |
| test_account_migration_preserves_legacy_authors_and_guards_downgrade | call | 923.9 |
| test_editor_ownership_and_audit_scope | call | 873.6 |
| test_workflow_migration_preserves_existing_status_and_guards_downgrade | call | 820.3 |
| test_publish_two_independent_reviews | call | 813.4 |
| test_multipart_and_managed_photos_follow_owner_and_public_scope | call | 771.4 |
| test_catalogue_groups_before_city_and_score_filters | call | 722.3 |
| test_deactivation_revokes_all_old_sessions_even_after_reactivation | call | 710.8 |
| test_half_step_migration_preserves_ratings | call | 668.9 |

## Normal koşuda en uzun 30 aşama

~~~text
1.16s call     tests/test_venue_display_controls.py::test_display_migration_preserves_legacy_and_guards_downgrade
1.07s call     tests/test_assistant_rate_limit.py::test_redis_window_expires_without_blocked_requests_charging_global_quota
0.99s call     tests/test_place_migration.py::test_foundation_data_is_preserved_and_can_be_published
0.90s call     tests/test_venue_scores.py::test_score_migration_round_trip_and_data_loss_guard
0.87s call     tests/test_semantic_search.py::test_rag_migration_preserves_historical_chunks_and_enforces_source
0.86s call     tests/test_venue_workflow.py::test_submission_approval_rejection_and_public_boundary
0.82s call     tests/test_editor_management.py::test_deactivation_revokes_all_old_sessions_even_after_reactivation
0.82s call     tests/test_public_seo.py::test_public_thumbnail_revalidates_visibility
0.78s call     tests/test_account_auth.py::test_account_migration_preserves_legacy_authors_and_guards_downgrade
0.74s call     tests/test_place_migration.py::test_half_step_migration_preserves_ratings
0.73s call     tests/test_venue_workflow.py::test_workflow_migration_preserves_existing_status_and_guards_downgrade
0.73s call     tests/test_multi_review.py::test_publish_two_independent_reviews
0.72s call     tests/test_multi_review.py::test_migration_preserves_identity_scores_audit_photos_and_chunks
0.72s call     tests/test_venue_workflow.py::test_editor_ownership_and_audit_scope
0.67s call     tests/test_venue_workflow.py::test_multipart_and_managed_photos_follow_owner_and_public_scope
0.65s call     tests/test_place_migration.py::test_admin_migration_rejects_downgrade_with_custom_photo_order
0.59s call     tests/test_public_seo.py::test_sitemap_tracks_each_public_evaluation
0.57s call     tests/test_public_seo.py::test_catalogue_groups_before_city_and_score_filters
0.53s call     tests/test_editor_management.py::test_duplicate_email_is_rejected_across_roles_and_case
0.53s call     tests/test_place_migration.py::test_admin_migration_preserves_public_status_and_photo_order
0.51s call     tests/test_multi_review.py::test_downgrade_refuses_to_drop_shared_venue
0.50s call     tests/test_admin_panel.py::test_login_throttle
0.48s call     tests/test_venue_workflow.py::test_only_published_venues_are_indexed_and_retrieved
0.47s call     tests/test_account_auth.py::test_invalid_and_inactive_credentials_get_same_response
0.46s call     tests/test_multi_review.py::test_managed_upload_belongs_to_the_attached_review
0.45s call     tests/test_admin_panel.py::test_editor_workflow
0.40s call     tests/test_venue_workflow.py::test_admin_audit_names_are_null_when_blank_or_unavailable
0.40s call     tests/test_editor_management.py::test_legacy_owner_and_bearer_can_manage_editors
0.39s call     tests/test_admin_panel.py::test_login_session_csrf_and_logout
0.39s call     tests/test_editor_management.py::test_admin_creates_lists_and_provisions_login
============================= 659 passed in 45.21s =============================
~~~
