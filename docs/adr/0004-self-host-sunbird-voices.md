# 4. Self-host Sunbird's voices under their published licence, without waiting for their reply

Status: accepted, 2026-11-24. Decided by Aaron.

Luganda and Swahili replies take 13 to 18 s to start on Sunbird's API, because it voices each sentence whole. The same models on our own GPU measured 0.34 s to first audio and 0.17 s to transcribe (`infra/modal/speech_trial_app.py`, 2026-11-24). On 2026-11-24 we asked Sunbird (info@sunbird.ai) whether we may serve their voices from our servers in a commercial product, whether the speakers consented to that, and which speaker IDs match their API voices. We decided not to wait for the answer.

## Decision

We may serve `Sunbird/orpheus-3b-tts-multilingual` and `Sunbird/faster-whisper-51-african-languages` from our own GPU, in the pilot and for paying customers, on the strength of their published licences:

- **The weights are Apache-2.0.** That licence allows commercial use, changes and self-hosting without asking.
- **Orpheus is a Llama 3.2 fine-tune.** The Llama 3.2 Community License applies to it as well. We keep its terms: "Built with Llama" is shown on the website, its Acceptable Use Policy binds every persona, and we stay far below 700 million monthly users.

This ADR changes who may run the voices. Paying for a GPU is decided separately, under ADR 0003.

## Risks we accept

- **The training recordings have no licence.** The `Sunbird/tts` dataset states none. Whether that carries over to a model trained on it is legally unsettled.
- **The voices are real people.** We do not know what the speakers agreed to. We do not present any voice as a named real person, and we do not clone or alter a speaker's voice.
- **Sunbird may object.** We use their free API key today and could lose it.
- **Customers may ask.** Our answer is this ADR: published Apache-2.0 weights, permission requested on 2026-11-24.

## Conditions

1. **Credit.** Aaron chose not to show credits or licences anywhere on the website (2026-11-24). Sunbird's credit and the Llama licence notice live in this ADR. Llama's licence asks for "Built with Llama" on a related website, interface, blog post, about page or product documentation; before self-hosted voices reach customers, it goes in the public product documentation.
2. **Stop on request.** If Sunbird, or a speaker through them, asks us to stop, we switch the affected languages back to Sunbird's API, or turn them off, within 7 days. This ADR is then superseded.
3. **Their answer wins.** Any reply from Sunbird replaces this decision. Their terms are recorded here, and we follow up if there is no reply by 2026-12-08.
4. **Speaker IDs are chosen by ear.** Sunbird has not told us which IDs match Namuli, Kato, Rehema and Salim. We pick IDs by listening, and the voice rows record the ID.
5. **No fine-tuning on these voices** until Sunbird answers.
