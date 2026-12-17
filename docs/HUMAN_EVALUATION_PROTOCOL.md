# Human Manual vs. ConfigGuard Evaluation Protocol

To keep automated scripted benchmarks strictly separate from human usability measurements, use this standardized protocol when collecting participant timing data for your conference paper.

## Experimental Design (Within-Subjects, Counterbalanced)
- **Participants:** $N \ge 10$ software developers or DevOps students/engineers.
- **Counterbalancing:** Half start with Approach A (Manual File Workflow), half start with Approach B (ConfigGuard Web UI) to prevent learning-effect bias.
- **Identical Task Suite (per environment: `development`, `testing`, `production`):**
  1. **Task T1 (Configuration Edit & Validation):** Locate `ecommerce/production/config.yaml`, update `application.replicas` from `4` to `6`, and verify that an intentionally injected `logging.level: DEBUG` + `payment.mode: sandbox` fault is caught before saving.
  2. **Task T2 (Environment Drift Identification):** Compare `development` vs. `production` configurations and list unintended/critical differences while ignoring expected overrides (`database.host`, `logging.level`, `payment.mode`).
  3. **Task T3 (Fault Recovery / Rollback):** Revert a faulty configuration change back to the last known good baseline and confirm the audit record.

## Data Recording Sheet

| Participant ID | Order | T1 Manual (s) | T1 ConfigGuard (s) | T2 Manual (s) | T2 ConfigGuard (s) | T3 Manual (s) | T3 ConfigGuard (s) | Manual Missed Errors | ConfigGuard Missed Errors |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| P01 | A→B | | | | | | | | |
| P02 | B→A | | | | | | | | |

## Computed Metrics
$$\text{Time Reduction (\%)} = \frac{T_{\text{manual}} - T_{\text{ConfigGuard}}}{T_{\text{manual}}} \times 100$$
