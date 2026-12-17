# User-level startup automation

IMOS can create and remove per-user login entries for applications and local development servers. These entries do not require administrator privileges and can be removed through IMOS.

## Create a startup entry

```powershell
imos automation startup add dashboard --command python --arg app.py --cwd C:\Projects\dashboard --url http://127.0.0.1:8000 --wait-seconds 60
```

IMOS asks for confirmation before writing the startup entry. The entry starts the configured command from its working directory. If a URL is supplied, the startup script waits for it to respond before opening it in the default browser.

## Inspect and remove

```text
imos automation startup list
imos automation startup remove dashboard
```

Removal also asks for confirmation.

## Platform behavior

- Windows: writes a launcher and PowerShell script in the current user's Startup folder.
- macOS: writes a per-user LaunchAgent in `~/Library/LaunchAgents`.
- Linux: writes a per-user XDG autostart desktop entry and helper script.

The scripts run with the current user's privileges. IMOS does not silently create administrator-level services or modify system-wide startup configuration. Keep startup commands limited to software you trust, and remove entries you no longer need.

## Limitations

Startup execution is subject to each operating system's login/session policies. Browser opening is attempted only after the supplied HTTP(S) URL responds or the configured wait window expires. IMOS cannot guarantee an application is healthy solely because its process started; verify the application's own logs and readiness endpoint.
