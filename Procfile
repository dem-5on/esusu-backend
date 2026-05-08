web: uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
blockchain-listener: python -m app.tasks.blockchain_listener
round-tasks: python -m app.tasks.round_tasks
gas-monitor: python -m app.tasks.gas_monitor
