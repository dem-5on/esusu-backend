# eSusu Backend Workers

The backend runs as three independent long-running processes:

- `web`: FastAPI API server.
- `blockchain-listener`: watches deployed Celo contracts and syncs emitted events into Postgres.
- `round-tasks`: watches active group contracts and calls `closeRound()` after round deadlines pass.
- `gas-monitor`: checks platform/gas-funder CELO balances and alerts admins before gas runs out.

Keep these processes separate. The API should not own blockchain polling because API restarts, scaling, or request load should not stop event sync.

## Local Development

Terminal 1:

```bash
cd backend
source env/bin/activate
uvicorn app.main:app --reload
```

Terminal 2, only when testing deployed/local contracts:

```bash
cd backend
source env/bin/activate
ENABLE_BLOCKCHAIN_SYNC=true python -m app.tasks.blockchain_listener
```

Terminal 3, only when testing deployed/local contracts:

```bash
cd backend
source env/bin/activate
ENABLE_BLOCKCHAIN_SYNC=true python -m app.tasks.round_tasks
```

Terminal 4, optional gas monitoring:

```bash
cd backend
source env/bin/activate
ENABLE_BLOCKCHAIN_SYNC=true python -m app.tasks.gas_monitor
```

## Procfile Hosts

Hosts that understand Procfiles can use `backend/Procfile`:

```Procfile
web: uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
blockchain-listener: python -m app.tasks.blockchain_listener
round-tasks: python -m app.tasks.round_tasks
gas-monitor: python -m app.tasks.gas_monitor
```

Set `ENABLE_BLOCKCHAIN_SYNC=true` only for the two worker process types after contract addresses and wallet secrets are configured.

## systemd

Templates live in `backend/deploy/systemd/`.

Before using them on a server:

- Update `WorkingDirectory` to the real backend path.
- Update `EnvironmentFile` to the real `.env` path.
- Update `ExecStart` to the real virtualenv path.
- Make sure `.env` contains production values and is readable only by the service user.

Example install:

```bash
sudo cp backend/deploy/systemd/esusu-*.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now esusu-api
sudo systemctl enable --now esusu-blockchain-listener
sudo systemctl enable --now esusu-round-tasks
sudo systemctl enable --now esusu-gas-monitor
```

Check status:

```bash
systemctl status esusu-api
systemctl status esusu-blockchain-listener
systemctl status esusu-round-tasks
systemctl status esusu-gas-monitor
```

Tail logs:

```bash
journalctl -u esusu-api -f
journalctl -u esusu-blockchain-listener -f
journalctl -u esusu-round-tasks -f
journalctl -u esusu-gas-monitor -f
```

## Required Env For Workers

The blockchain workers need:

- `ENABLE_BLOCKCHAIN_SYNC=true`
- `DATABASE_URL`
- `CELO_RPC_URL`
- `CELO_CHAIN_ID`
- `GROUP_FACTORY_CONTRACT_ADDRESS`
- `CGHS_TOKEN_ADDRESS`
- `PLATFORM_WALLET_PRIVATE_KEY`
- `GAS_FUNDER_PRIVATE_KEY` if different from platform wallet
- `CONTRACTS_ARTIFACTS_DIR`
- wallet secret backend envs
- `GAS_ALERT_MIN_BALANCE_CELO`
- `GAS_ALERT_RECIPIENT_USER_IDS`
- `GAS_MONITOR_INTERVAL_SECONDS`

Optional tuning:

- `BLOCKCHAIN_START_BLOCK`
- `BLOCKCHAIN_CONFIRMATIONS`
- `BLOCKCHAIN_MAX_BLOCK_RANGE`
- `BLOCKCHAIN_POLL_INTERVAL_SECONDS`

Validate worker env before starting a process:

```bash
ENABLE_BLOCKCHAIN_SYNC=true python scripts/check_worker_env.py blockchain-listener
ENABLE_BLOCKCHAIN_SYNC=true python scripts/check_worker_env.py round-tasks
```

## Operational Notes

- Run only one `blockchain-listener` instance per database unless you add distributed locking.
- Run only one `round-tasks` instance per database unless you add distributed locking.
- If a worker crashes, it is safe to restart. Event processing is idempotent through `blockchain_events(tx_hash, log_index)`.
- `round-tasks` may submit duplicate `closeRound()` attempts if multiple instances run. Keep it single-instance for now.
