# Pre-registration files

Frozen pre-registration referenced in `results/FINAL-REPORT.md`:

- `prereg/design.md` frozen SHA-256:
  `009ccc0006a997cf279e3196428bedd829ebdcad609b45ad0b12d71c4e95f8d6`
- `prereg/AMENDMENTS.md` A0–A5 text SHA-256:
  `93101247f045cdf400b34339fd4d9f40326578fecaffccdaddfe139ca4c83045` (preserved verbatim);
  the published copy appends A6 (dated 2026-12-21 post-data corrections/deviations) and has
  SHA-256 `aec3491e5c0358385bed42738939c00d646d4756043d8e5e9abfa0380515a1ea`.

The published `prereg/design.md` differs from the frozen file only by scrubbing private/local
identifiers from the text (the local source-text path and paper wording, internal gateway
hostname, local gateway-config path, and internal environment-variable prefix). No scientific
content, hypothesis, method, parameter, or outcome definition was changed. Its published SHA-256
is `46cee38cdc2d4c4cca5a54099f8de0872d3bee349cabd5ca307a06cbe74cae88`.

Note: `design.md` §2's claim that the same full owner text is used as in the paper is a
documented deviation—the four numbered rules match Table 1, but the opener/closer are
repo-constructed (854 vs 862 chars in Fig. 5). See `../DEVIATIONS.md` and A6. Raw result JSONs
and logs were not changed.
