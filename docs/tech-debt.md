# Technical debt

Deferred decisions and known gaps. Remove an entry when it is resolved.

## Profile fields the app's contracts do not have

Added to the backend before aligning with the app, and absent from `@eden/contracts`:

- `other_allergies` and `disliked_ingredients`: free-text exclusions matched against recipe ingredients.
- `timezone` and `locale` on the user profile: "current week" falls back to UTC without them.
- `terms` and `privacy` consents: the app only has `health_data_processing` and `ai_coach`.

Decide whether to add them to the app's contracts or drop them from the backend. Until then they
are not part of the synced state.

## Google Cloud project for the coach

The coach will run Claude on Vertex AI in `europe-west1`. The GCP project is not chosen yet
(`goalitycs-app`, the Firebase project, or a new one), and the models must be enabled in Model
Garden for that region before launch.
