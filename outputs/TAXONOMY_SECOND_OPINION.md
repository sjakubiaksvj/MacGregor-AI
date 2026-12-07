# Second opinion on the AI part taxonomy

Run 2026-12-07 09:29 UTC. The committed taxonomy (Claude Opus 5.5 (claude-opus-5-5) inside Claude Code during the build session; no API key on the build machine) vs a blind re-classification by `openai/gpt-oss-120b` with the same prompt and schema.

| Measure | Result |
|---|---|
| Part families | 29 |
| Same copyability tier | 22/29 (76%) |
| Cohen's kappa (nominal / linear-weighted) | 0.616 / 0.644 |
| H5 verdict, committed taxonomy | Real gap, wrong cause |
| H5 verdict, second model's taxonomy | Real gap, wrong cause |
| H5 like-for-like view, second model | High copyability (outside Compressors): 36.4% of 19,946 lines vs Low copyability (outside Compressors): 34.5% of 7,591 lines (p = 0.00458) |

## Families the models disagree on

| Family | Claude | Second model | Second model's reason |
|---|---|---|---|
| Bearing pad | High - Commodity/Wear | Medium | Standard bearing pad size is drawing‑specific but can be machined by third‑party metal shops. |
| Bushing | High - Commodity/Wear | Medium | Bushings are engineered to part drawings but are simple machined components available from many suppliers. |
| Compression bar | High - Commodity/Wear | Medium | A machined bar to a specific length and tolerance; third‑party metal fabricators can produce it. |
| Hatch cover packing | High - Commodity/Wear | Not applicable - Charge | Packing material is a service item rather than a replaceable component. |
| Hydraulic pump | Medium | Low - Proprietary/Complex | Pumps are integral OEM designs with specific internal geometry and control integration. |
| Piston ring set | High - Commodity/Wear | Medium | Ring dimensions are compressor‑specific but can be sourced from specialist bearing manufacturers. |
| Valve plate | High - Commodity/Wear | Medium | Plate geometry is drawing‑specific but can be machined by external shops. |
