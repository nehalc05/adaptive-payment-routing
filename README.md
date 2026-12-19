# Adaptive Payment Routing System

A simulation-based portfolio project that explores how to intelligently route payments to different gateways.

The goal of the finished system is to choose a payment gateway based on signals such as:

- Success probability
- Transaction cost
- Latency
- Changing gateway performance over time

The project will combine machine learning with multi-armed bandit techniques to adapt routing decisions as conditions change.

## Current development stage

**Phase 1 – Initial setup (completed).**

This repository currently contains only the basic project structure and placeholder files. No simulator, routing logic, API, database, or dashboard has been implemented yet.

## Planned features (future phases)

These are planned for later and are **not implemented yet**:

1. Three simulated payment gateways
2. Different gateway success rates, latency, and transaction fees
3. Payment method and transaction amount eligibility checks
4. Simulated gateway failures and pending transactions
5. Random, round-robin, and static routing baselines
6. A machine learning success prediction model
7. Thompson Sampling for adaptive gateway selection
8. CUSUM for gateway performance change detection
9. Idempotency keys and safe retry mechanisms
10. FastAPI backend, SQLite database, and Streamlit dashboard

## Project structure

```text
adaptive-payment-routing/
├── app/
│   ├── __init__.py
│   ├── gateways/
│   │   ├── __init__.py
│   │   ├── gateway.py
│   │   └── simulator.py
│   └── main.py
├── tests/
│   └── __init__.py
├── config/
├── data/
├── requirements.txt
├── .gitignore
└── README.md
```

## Requirements

- Python 3.x
- No third-party packages are required at this stage (`requirements.txt` is intentionally empty)

## Getting started (Windows, VS Code)

1. Open the `adaptive-payment-routing` folder in VS Code.
2. Activate the virtual environment in the VS Code terminal:

   ```powershell
   .\venv\Scripts\Activate.ps1
   ```

   If PowerShell script execution is blocked, you can use:

   ```cmd
   .\venv\Scripts\activate.bat
   ```

3. Run a Python file from the project (example):

   ```powershell
   python app\main.py
   ```

## How to run tests

From the project root (with the virtual environment available):

```powershell
venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Notes

- The `venv/` directory is for local development and is excluded from version control.
- The `data/` and `config/` folders are placeholders for future phases.
