# CI/CD and packaging

Push → Windows CI → pinned dependencies → lint and tests → PyInstaller build → Inno Setup → smoke test → SHA256 and artifacts → tagged GitHub Release. Test on clean Windows without Python; verify model downloads, upgrades, uninstall, offline operation and multiprocessing freeze_support. Measure process-tree memory, CPU, startup, command accuracy, false activations and latency before/after.

Current `installer.iss` expects `dist/GestureFlow/*` and outputs `Output/GestureFlow_Setup.exe`. No spec or CI workflow in audited archive. Steps 42–45 implement and validate packaging; Step 3 checks dependencies. Proposed CI uses least-privilege permissions, no personal credentials, pinned dependencies and release tags. No build executed.
