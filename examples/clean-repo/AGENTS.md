# AGENTS.md

## Entry Points
- Core library exports live in `src/index.ts`.
- Scripts and dependencies are defined in `package.json`.

## Verification
- Run `npm run test` and `npm run typecheck` before finishing any change.

## Boundaries
- Never commit secrets, tokens, or local machine paths.
- Do not modify files outside the requested task scope.
