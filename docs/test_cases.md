# Test Cases — Leaf Disease Check

Automated tests: `.venv\Scripts\python -m pytest -q` (148 tests + 1 optional Atlas test).

## Automated
| ID | Requirement | Case | Input | Expected | Automated test |
|---|---|---|---|---|---|
| TC-01 | FR-4 | Every class is recognised | 15 PlantVillage sample photos | Predicted label = true label (15/15) | `test_model_service.py::test_each_sample_is_classified_correctly` |
| TC-02 | FR-4 | Healthy vs diseased verdict | tomato-healthy / tomato-late-blight | `healthy` / `diseased` | `test_verdict_healthy_vs_diseased`, `test_predict_healthy_sample` |
| TC-03 | FR-5 | Probabilities valid, top-3 sorted | potato early blight | sum ≈ 1, top-3 descending | `test_probabilities_are_valid_and_top3_sorted` |
| TC-04 | FR-4 | Preprocessing output | 640×480 JPEG | shape (1,224,224,3), float32, 0–255 | `test_preprocess_shape_dtype_and_range` |
| TC-05 | FR-4 | Phone photo rotation | JPEG with EXIF orientation 6 | image rotated upright | `test_exif_rotation_is_applied` |
| TC-06 | FR-4 | Transparent PNG | fully transparent PNG | treated as white, HTTP 200 | `test_transparent_png_is_flattened_onto_white`, `test_transparent_png_is_accepted` |
| TC-07 | FR-8 | Wrong file type | `notes.txt` (text/plain) | 400 + message, nothing saved | `test_predict_rejects_bad_uploads` |
| TC-08 | FR-8 | Empty file | 0 bytes | 400 | `test_predict_rejects_bad_uploads` |
| TC-09 | FR-8 | Corrupt image | random bytes as image/jpeg | 400 | `test_predict_rejects_bad_uploads`, `test_invalid_input_raises` |
| TC-10 | FR-8 | File too large | 4 MB + 1 byte | 413 | `test_predict_rejects_bad_uploads` |
| TC-11 | FR-7 | Low-confidence flag | plain grey image | flag = (confidence < 0.70) | `test_low_confidence_flag_matches_threshold` |
| TC-12 | FR-6 | Disease info for all labels | 15 current + 38 PlantVillage labels | every label has description, cause, tips | `test_disease_info.py::test_every_label_has_info` |
| TC-13 | FR-9 | Prediction saved without image | valid upload | record saved, image bytes not stored | `test_predict_diseased_sample` |
| TC-14 | FR-9 | Feedback | 👎 + actual label | 200, stored on record | `test_feedback_flow` |
| TC-15 | FR-9 | Feedback errors | unknown id / unknown label | 404 / 422 | `test_feedback_unknown_id_is_404`, `test_feedback_rejects_unknown_label` |
| TC-16 | FR-10 | History order | two uploads | newest first | `test_history_newest_first` |
| TC-17 | FR-10 | Statistics | 3 uploads + 1 feedback | totals 3 / 1 / 2, accuracy 100% | `test_stats` |
| TC-18 | NFR-3 | Database down | repository raises on save | prediction 200, `saved: false` | `test_prediction_still_works_when_database_is_down` |
| TC-19 | NFR-3 | No database configured | NullRepository | history disabled, feedback 503, health "disabled" | `test_without_database_history_is_disabled` |
| TC-20 | FR-11 | Health & classes endpoints | — | 200, 15 classes, 3 crops | `test_health`, `test_classes` |
| TC-21 | FR-9 | Real Atlas round trip (optional) | MONGODB_URI set | save, history, feedback, stats work | `test_mongo_integration.py` |
| TC-22 | FR-9/10 | DynamoDB storage (simulated AWS, moto) | save 3, feedback, stats | newest-first history, feedback stored, totals correct | `test_dynamo_repository.py` |
| TC-23 | FR-9 | Full API flow on DynamoDB | predict → feedback → history → stats → health | saved, 👎 stored, `database_backend: dynamodb` | `test_full_api_flow_with_dynamodb` |
| TC-24 | NFR-4 | Keyless AWS credentials | Vercel OIDC token (stubbed STS) | temporary role credentials; clear error without token | `test_oidc_token_is_exchanged_for_role_credentials`, `test_missing_oidc_token_gives_clear_error` |
| TC-25 | FR-12 | Real leaf photos pass the leaf-photo check | 15 samples × original, browser-resized, close-up crop, darker, blurred | all 75 pass | `test_leaf_check.py::test_every_sample_leaf_photo_passes` |
| TC-26 | FR-12 | Obvious non-leaves are rejected | flat colours, smooth gradient, random noise, checkerboard, text page | `blank` / `noise` / `no_leaf_colours` | `test_flat_colour_is_blank`, `test_smooth_gradient_is_blank`, `test_random_noise_is_rejected`, `test_checkerboard_pattern_is_rejected`, `test_text_page_has_no_leaf_colours` |
| TC-27 | FR-12 | API answer for a non-leaf image | grey, plain green, noise, text page | 200, verdict `not_leaf`, confidence `null`, reason, nothing saved; check can be turned off | `test_not_a_leaf_photo_gets_not_leaf_answer`, `test_leaf_check_can_be_turned_off` |
| TC-28 | FR-12 | Model `Not_a_leaf` class (retrained model) | stubbed model output; 3-way rule | verdict `not_leaf` (code `model`), not saved; largest of P(healthy) / P(diseased) / P(not a leaf) wins | `test_model_not_a_leaf_class_gives_not_leaf_answer`, `test_three_way_verdict`, `test_not_a_leaf_class_info` |

## Manual UI checks (local and on Vercel)
| ID | Steps | Expected |
|---|---|---|
| UI-01 | Drag a JPG onto the drop area | Preview shown, "Analyze leaf" enabled |
| UI-02 | Click a sample photo | Analysis runs automatically; correct class shown |
| UI-03 | Upload a large phone photo (5–10 MB) | Works: the browser resizes it before upload |
| UI-04 | Upload a `.txt` file | Red error: "Please choose an image file…" |
| UI-05 | Upload a leaf of an unsupported plant | Verdict shown + yellow "Not sure" warning when confidence < 70% |
| UI-06 | Click 👎, choose the correct class, Send | "Thanks!" message; history row shows 👎 |
| UI-07 | Open on a phone (≈375 px wide) | Single column, no horizontal scrolling |
| UI-08 | Switch OS to dark mode | Dark theme, readable contrast |
| UI-09 | Open `/docs` | Interactive API documentation |
| UI-10 | Upload a non-leaf image (plain wall, document, screenshot of noise) | Grey "🚫 Not a leaf photo" card with the reason; no confidence, no details, no feedback buttons; not in history |
