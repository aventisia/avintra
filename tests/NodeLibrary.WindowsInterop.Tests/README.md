# NodeLibrary.WindowsInterop.Tests

Interactive integration test harness for the Windows interop patterns `NodeLibrary` relies on. It does not reference `NodeLibrary`; it re-declares the same P/Invoke definitions (`KeyboardHelper` is internal to `NodeLibrary`). These are **not unit tests** — they exercise real Windows APIs: `user32.dll` `SendInput` and mouse calls, GDI+ screen capture, and user-scope environment variables.

Use this project to:

- Verify that `SendInput` struct layouts match the native Windows ABI.
- Smoke-test keyboard and mouse simulation.
- Check screen capture and user environment variables in isolation.
- Debug failures without launching the full desktop app or RunnerApp.

## Requirements

- Windows 10/11
- .NET 8 SDK
- Run from an interactive desktop session (not a Windows service or SSH session without a desktop)

## Run

```powershell
cd tests/NodeLibrary.WindowsInterop.Tests
dotnet run
```

Choose an option from the interactive menu, or pass a test number or `A` to run one test or all of them without the menu:

```powershell
dotnet run -- <n|A>
```

Many tests visibly affect your machine (e.g., they send keystrokes or move the mouse), so run with care.

## Structure

```
Native/              P/Invoke struct definitions (INPUT, KEYBDINPUT, etc.)
Tests/
  MouseAndKeyboard/  KeyboardHelper/MouseHelper interop tests
  Workstation/       Screenshot test
  System/            Environment variable test
```

## Adding a new test

1. Create a class under `Tests/<Category>/` implementing `IInteropTest`.
2. Return the display name from `Name` and the menu group from `Category`.
3. Run the Windows API call inside `RunAsync` and report success or failure.
4. Register the test in `Program.cs`.
