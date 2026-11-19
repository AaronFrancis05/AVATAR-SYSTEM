# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Next.js on Vercel for the public site, dashboard, playground, consent pages and `/api/v1` (`apps/web`); an embeddable widget in shadow DOM (`apps/widget`); the 3D avatar player in `avatar-assets/web/player` (three-vrm). Designs live in Figma file `cV33mPaNorh91AavTnLcQk` until built.

## Users

Anyone who wants a talking avatar for their own purpose, configured to their own specification (confirmed by Aaron, 2026-11-17):

- Schools and tutors: lessons and practice in Luganda, Swahili and English.
- Clinics and front desks: answering routine questions out loud.
- Content creators: script-to-video with a stock avatar or, later, their own consented twin.
- Individuals: a personal avatar for their own use.
- Developers who integrate any of the above through the API, SDK or widget.

End users talk to avatars inside a customer's site or app and have no account. Avatar subjects grant and revoke consent from a phone. Deaf reviewers rate sign clips. Platform operators handle safety reports.

## Product Purpose

A live talking-avatar platform: a person speaks, and an avatar answers out loud with a face, a voice and captions, in their language. It also renders videos from a script. Success for v1.0 is a free pilot that works end to end: create a persona, talk live, render a video, preview a sign clip.

## Positioning

Launch languages include Luganda and Swahili, not only English. Likeness is consent-first: no avatar of a real person without a recorded, revocable consent, and revocation deletes everything derived. Every avatar is labelled as AI, every export carries C2PA. 3D avatars render on the user's own device, so they work on low-end phones and slow connections.

## Operating Context

- Live session: browser or phone, microphone, captions on, session states Connecting, Listening, Thinking, Speaking, Recovering, Ended.
- Persona setup: instructions, knowledge files, tools, voice, language, render mode (3D or 2D).
- Consent: a mobile page where the subject reads a random phrase on camera; a revocation link with an identity code; a deletion certificate.
- Billing: prepaid credits, warning at 20%, stop at zero; test mode only in the pilot.

## Capabilities and Constraints

- Stock avatars: Amara (AV-01) is built and QA-passed; Daniel (AV-02) does not exist yet.
- Measured reply time (end of speech to first audio, hosted speech, eu-north-1): median 1,373 ms, p95 1,663 ms over 10 turns. Target is 1.0 s median.
- Not in v1.0: photo avatars, video twins of people outside the team, voice cloning, card payments, liveness and face match.
- Sign language motion only ever comes from recorded files; it is never generated.
- The site must have cookie consent and a privacy policy (Aaron, 2026-11-17).

## Brand Commitments

- Name: "Remwa Avatars" (Aaron, 2026-11-19; was the working name "Avatar Platform"). Logo v4: the content frame with the avatar inset breaking out of its corner, the inset holding Amara (stock avatar AV-01, our own render, so no real person's likeness); the geometric figure stands in below 32 px (favicon). Figma `Logo / Remwa mark` (28:90) and board "Logo v4 · Remwa Avatars" (101:11); files from `tools/design/make_logo.py` in `apps/web/public/brand/`.
- Copy uses no em-dashes (Aaron, 2026-11-17).
- No gradient fills or filters; not playful or cartoonish; not dark or terminal-style; no decorative African patterns used as a theme (Aaron, 2026-11-17).
- The landing page has motion and a 3D motion hero: since 2026-11-19 a Blender studio-desk scene (Mobbin 3D references), not the avatar; the avatar appears lower on the page.

## Evidence on Hand

- Amara renders: `avatar-assets/renders/motion/*_still_front.png`, lip-sync test videos in English, Luganda and Swahili (`avatar-assets/renders/lipsync_test_AV-01_*.mp4`).
- Live 3D player with visemes: `avatar-assets/web/player`.
- No customers, testimonials, logos, press or pricing beyond the free pilot allowance (30 live, 5 video minutes a month). Do not invent any.

## Product Principles

1. Consent before likeness, always visible and always revocable.
2. The avatar is always labelled as AI; nothing pretends to be a person.
3. Speak the user's language, including languages big platforms skip.
4. Report real numbers, including the ones that miss target.
5. Work on the phone and connection people actually have.

## Accessibility & Inclusion

WCAG 2.2 AA for the dashboard and widget (NFR-ACC-01). Live captions in every session (NFR-ACC-02).
