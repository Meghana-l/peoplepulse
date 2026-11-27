# Deploy

1. Push this folder to a new GitHub repo named `peoplepulse`.
2. In Vercel: Add New Project, import the repo, leave the settings alone, Deploy.
3. Optional: add `FRED_API_KEY` (the same free key as FirmPulse) under Settings, Environment Variables, then Redeploy.
   The badge changes from SAMPLE to LIVE.

Local: `pip install -r requirements.txt`, then `python dev_server.py` and open http://localhost:3000.
Tests: `pip install pytest`, then `python -m pytest tests -q`.
Monthly report: `python scripts/monthly_report.py --sample`.
