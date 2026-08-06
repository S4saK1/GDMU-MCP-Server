# AcademicCopilot Windows Installer (RC-5)

## One-click experience

```
双击 AcademicCopilotSetup.exe
  -> 启动本地 API/静态服务 (port 8787)
  -> 打开浏览器 Playground
```

No Docker, no Python required on the target machine.

## Build (developer machine)

```powershell
python -m pip install pyinstaller
.\installer\build.ps1
```

Then install [Inno Setup](https://jrsoftware.org/isinfo.php) and compile
`installer/AcademicCopilotSetup.iss` to produce `AcademicCopilotSetup.exe`.

## What the launcher serves

- `/playground/index.html` - interactive transcript / planner / evidence
- `/benchmark/index.html` - benchmark dashboard
- `/website/index.html`  - project site
- `/demo/`               - demo dataset (Alice / Bob / Charlie)
