Aerohive AP230 SSH Manager - v3 (auth fixes)

This package contains a ready-to-run Python tool to manage Aerohive AP230 (stand-alone mode) over SSH.
It includes improved authentication fallback (tries SSHClient password, then Transport.auth_password, then interactive).

Files:
- main.py
- aerohive_manager.py
- requirements.txt
- config.yaml (sample)
- README.md

Usage:
1) pip install -r requirements.txt
2) python main.py
