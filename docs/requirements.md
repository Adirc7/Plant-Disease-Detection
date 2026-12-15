# Requirements Specification — Leaf Disease Check

## 1. Purpose
A public web application where anyone can upload a photo of a plant leaf and immediately see whether
the leaf looks **healthy or diseased**, the most likely disease, the model's confidence and basic care tips.
Predictions and user feedback are stored (without the image) so the team can measure real-world accuracy.

## 2. Users
| User | Goal |
|---|---|
| Farmer / gardener / student | Check a leaf quickly from a phone or computer, without installing anything |
| Project team (developers) | Monitor usage, collect feedback, swap in an improved model |

## 3. Functional requirements
| ID | Requirement |
|---|---|
| FR-1 | The user can select a leaf photo with a file picker or by drag-and-drop (JPG, PNG, WEBP, BMP). |
| FR-2 | The page shows a preview of the selected photo before analysis. |
| FR-3 | The user can try built-in sample photos with one click. |
| FR-4 | The system predicts the leaf's class and returns a **Healthy / Diseased** verdict with its confidence. |
| FR-5 | The system shows the most likely disease, the plant, and the top-3 possibilities with confidence bars. |
| FR-6 | The system shows a short description, the cause and care tips for the predicted class. |
| FR-7 | When the top-class confidence is below 70%, the page warns that the result is uncertain and lists the supported plants. |
| FR-8 | Invalid uploads (not an image, empty, corrupt, larger than 4 MB) produce a clear error message and are not processed. |
| FR-9 | Each prediction is saved to MongoDB (metadata only). The user can mark a result correct/incorrect and optionally choose the correct class. |
| FR-10 | The page lists recent predictions and statistics (totals, healthy vs diseased, feedback accuracy) when the database is available. |
| FR-11 | The API is documented automatically (OpenAPI at `/docs`). |
| FR-12 | Images that are clearly not a leaf photo (blank or one flat colour, random noise or a repeating pattern, no green/yellow/brown leaf colours) get a **"Not a leaf photo"** answer with the reason and no confidence, and are not stored. A model trained with a `Not_a_leaf` class gives the same answer for harder cases (objects, animals, places). |

## 4. Non-functional requirements
| ID | Category | Requirement |
|---|---|---|
| NFR-1 | Performance | A warm prediction completes in under 2 s end-to-end; model inference itself is under 100 ms on CPU. |
| NFR-2 | Availability | The app is deployed on Vercel and reachable from any modern browser over HTTPS. |
| NFR-3 | Resilience | If the database is missing or down, predictions still work (history is hidden, `saved: false`). |
| NFR-4 | Privacy | Uploaded images are never stored; only prediction metadata is saved. Secrets are kept in environment variables, never in code. |
| NFR-5 | Portability | The model is a swappable bundle (`model/plant_disease.tflite` + `model/class_names.json`); upgrading needs no code change. |
| NFR-6 | Usability | Responsive layout (phone to desktop), light/dark themes, keyboard accessible, results announced to screen readers. |
| NFR-7 | Limits | Uploads ≤ 4 MB (the browser resizes photos to 512 px first, so normal phone photos always fit Vercel's 4.5 MB limit). |
| NFR-8 | Maintainability | Layered design (API → services → repository), automated tests for every layer. |

## 5. Constraints & assumptions
- The current model was trained on PlantVillage photos (single leaf, plain background) for 3 crops:
  bell pepper, potato and tomato (15 classes). Field photos and other plants can give wrong results; FR-7 and FR-12 mitigate this. Without a `Not_a_leaf`
  class the model always picks one of its classes, even for non-leaf images, often with high confidence.
- A 38-class model (14 crops) plus a `Not_a_leaf` class can be trained with `training/Train_38_classes_Colab.ipynb`
  and dropped in (NFR-5).
- Vercel Hobby plan limits: Python function bundle ≤ 500 MB, request body ≤ 4.5 MB, 2 GB memory.
- The tool is educational and does not replace professional agricultural advice.
