---
world: Evidence Desk
mode: operate
scope: app
---

# RecruitAI design system

RecruitAI is a recruiter workbench: a careful instrument for reviewing candidate evidence, not a marketing dashboard. The Evidence Desk pairs warm paper with deep navy and a restrained teal accent. The first thing on each screen is the task a recruiter came to do.

## Visual world

- Warm paper (#F4F5F0) and navy (#142535) surfaces use slim dividers, without floating shadows, gradients, glass, or glow.
- Muted teal (#26635A) identifies the primary action and highlights data where useful.
- Plain text and measured scales provide context for evidence, versions, and scores; color is not the only signal.
- Green and red are reserved for confirmed status and errors.
- Host Grotesk is the reading face. Atkinson Hyperlegible Mono is limited to IDs, timestamps, ranks, scores, and other measured output.

## Layout

- Signed-in screens group all navigation into a compact sidebar; narrow screens use a labeled menu.
- The signed-out home is a dark, typographic introduction with the custom RecruitAI mark and exactly two actions: create account and sign in.
- Sign-in and registration use the signed-out homepage palette and illustration; mobile is form-first. When opened from home, the account form slides into the left text area while the illustration on the right stays visible and disables the motion when reduced motion is requested. Direct authentication links still use full pages. The overview leads with the real pipeline chart, not a decorative hero.
- Content is capped and centered, with tables preferred over card collections for comparison and ranking.
- Related panels share one surface and are divided by rules.
- The evidence comparison table and citation trail are the signature product objects.

## Components

- Controls are 40px visually with at least a 44px hit target.
- One teal primary action per screen; secondary actions use outline or text treatment.
- Inputs use the deepest paper step with persistent borders and immediate focus rings.
- Badges communicate state only and remain sentence case.
- Loading, empty, error, disabled, and full states use the same spatial footprint where practical.

## Motion

Motion communicates state only. Use short color, opacity, and transform transitions. No entrance choreography, parallax, hover tilt, or continuously moving decoration. Reduced-motion preferences remove nonessential transitions.

## Content

Headings name the task or record. Buttons use a verb and object. Scores are always paired with context, and positive recommendations expose their supporting evidence. Never invent proof, metrics, or hiring claims.
