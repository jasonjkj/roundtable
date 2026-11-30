# DSH solo vs Teams · RESULTS

- date: 2026-11-30
- dsh_version: 0.2.2-rc.5
- model: ark-code-latest
- teams_available: yes
- blocked_reason: (none)

## Teams gate (Task 6)

- **Probe**: exit 0, final answer `YES-TEAM` (headless `--json` run).
- **Enable (headless)**:
  1. Use `--profile headless` (extends `dsh-base`; mounts `agent-team` + `tool-agent-team`).
  2. Add overlay `/tmp/dsh_trial_20261130/runtime/team-mode.patch.yml`:
     ```yaml
     - id: agent-team
       config:
         defaultEnabled: true
     ```
  3. Launch: `npx -y node@26.0.0 "$BIN" --profile headless --patch dsh.patch.yml --patch team-mode.patch.yml ...`
  4. New root sessions persist `team/mode` with Team tools/guidance before first model step (`dsh-agent-team` README; SDK guide § Enable Team mode).
- **Not available in headless**: conversation-menu **Use Agent Teams** (UI only); headless must use patch/`defaultEnabled`.
- **Runtime**: `DSH_HOME` per run; map `QF_GENERATOR_KEY` from env if patch `apiKeyEnv` is unset (same as solo).

## Runs

| 题 | mode | 验收 | 墙钟(s) | 成本档 | 返工 | 备注 |
|---|---|---|---:|---|---:|---|
| T01 | solo | pass | 20 | 低 | 0 | node26 headless；无 team patch；首轮 verify 过 |
| T01 | teams | pass | 76 | 中 | 0 | team-mode patch；2 成员分工（parse/format）；有协作信号；墙钟>solo×2 |
| T02 | solo | pass | 12 | 低 | 0 | node26 headless；无 team patch；首轮 verify 过 |
| T02 | teams | pass | 164 | 高 | 0 | team-mode patch；2 成员分工改 config；有协作信号；墙钟>solo×2 |
| T03 | solo | pass | 37 | 低 | 0 | node26 headless；无 team patch；首轮 verify 过 |
| T03 | teams | pass | 239 | 高 | 0 | team-mode patch；2 成员实现+评审；有协作信号；墙钟>solo×2 |

## Verdict

- teams_wins: 0
- hard_gate_met: no
- conclusion: Teams 三题均验收过且有真实协作信号，但墙钟均远超 solo×2、返工未更少，未达 ≥2/3 优于 solo 的硬门槛。
