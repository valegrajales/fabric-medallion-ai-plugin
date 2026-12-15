# DailyRevenue

Design: `603036ffc0d184edb1bbf31a9fcc2d5ec6e9d76c065f282df18bd024036935fb`
Local review: SYNTHETIC-LOCAL-EXAMPLE-ONLY

```mermaid
flowchart TD
  B_lines[B_lines: copy] --> check_B_lines
  B_channel[B_channel: copy] --> check_B_channel
  S_lines[S_lines: notebook] --> check_S_lines
  check_B_lines --> S_lines
  S_channel[S_channel: dataflow] --> check_S_channel
  check_B_channel --> S_channel
  G_revenue[G_revenue: notebook] --> check_G_revenue
  check_S_lines --> G_revenue
  check_S_channel --> G_revenue
```

- **B_lines** → `mb_bronze_lines_1d1b5486bf3d7a09`: Retain raw lines. Alternative: A separate reviewed export if a connector cannot reach the source. Rules: `B_lines_rules`.
- **B_channel** → `mb_bronze_channel_e6d0d1aef420c568`: Retain lookup. Alternative: A separate reviewed export if a connector cannot reach the source. Rules: `B_channel_rules`.
- **S_lines** → `mb_silver_lines_e3ed7864d457ff73`: Preserve exact decimals in Spark. Alternative: Gen2 only after proving decimal preservation and join semantics. Rules: `S_lines_rules`.
- **S_channel** → `mb_silver_channel_3345ca77339c8a23`: Steward-owned code cleanup in M. Alternative: Spark if lookup volume grows. Rules: `S_channel_rules`.
- **G_revenue** → `mb_gold_revenue_0af926ee4286a34a`: Validate many-to-one coverage and aggregate paid lines. Alternative: Gen2 only after proving decimal preservation and join semantics. Rules: `G_revenue_rules`.
