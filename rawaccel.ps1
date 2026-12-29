# Lanes <-> Raw Accel bridge: does what Raw Accel's writer.exe does, through Raw Accel's own wrapper.dll.
#   rawaccel.ps1 <RawAccel folder> read            print the driver's active settings as JSON
#   rawaccel.ps1 <RawAccel folder> apply <file>    validate a settings.json and send it to the driver
#   rawaccel.ps1 <RawAccel folder> check <file>    validate only: print "ok" or Raw Accel's own error; the driver is not touched
#   rawaccel.ps1 <RawAccel folder> curve <file> <speeds>
#                                                  Raw Accel's own maths, run here and not in the driver: for each input
#                                                  speed (counts/ms, comma-separated) print "speed sensitivity" as JSON
#   rawaccel.ps1 <RawAccel folder> limits          the most points a drawn curve may have
param([Parameter(Mandatory)][string]$Dir, [Parameter(Mandatory)][ValidateSet("read", "apply", "check", "curve", "limits")][string]$Cmd,
      [string]$File, [string]$Speeds)
$ErrorActionPreference = "Stop"
try {
    [void][Reflection.Assembly]::LoadFrom((Join-Path $Dir "Newtonsoft.Json.dll"))
    [void][Reflection.Assembly]::LoadFrom((Join-Path $Dir "wrapper.dll"))
    [void][VersionHelper]::ValidOrThrow()  # driver and wrapper versions must match
    if ($Cmd -eq "read") {
        [Console]::Out.Write([DriverConfig]::GetActive().ToJSON())
    } elseif ($Cmd -eq "limits") {
        [Console]::Out.Write('{"lut_points": ' + [AccelArgs]::MaxLutPoints + '}')
    } elseif ($Cmd -eq "check" -or $Cmd -eq "curve") {
        $r = [DriverConfig]::Convert([IO.File]::ReadAllText($File))
        if ($r.Item2) { [Console]::Error.Write("Bad settings: " + $r.Item2); exit 1 }
        if ($Cmd -eq "check") { [Console]::Out.Write("ok"); exit 0 }
        $acc = $r.Item1.accels[0]
        $t = 1000.0  # a long frame, so slow speeds still come out as whole counts
        $out = foreach ($v in ($Speeds -split ",")) {
            $sp = [double]::Parse($v, [Globalization.CultureInfo]::InvariantCulture)
            $n = [int][Math]::Max(1, [Math]::Round($sp * $t))
            $o = $acc.Accelerate($n, 0, 1.0, $t)
            "[" + ($n / $t).ToString("R", [Globalization.CultureInfo]::InvariantCulture) + "," + ($o.Item1 / $n).ToString("R", [Globalization.CultureInfo]::InvariantCulture) + "]"
        }
        [Console]::Out.Write("[" + ($out -join ",") + "]")
    } else {
        $r = [DriverConfig]::Convert([IO.File]::ReadAllText($File))
        if ($r.Item2) { [Console]::Error.Write("Bad settings: " + $r.Item2); exit 1 }
        # Recheck immediately before the write. Loading the wrapper can take time.
        try {
            $names = @(Get-Process -ErrorAction Stop | ForEach-Object { $_.ProcessName })
            if (!$names.Count -or ($names -contains "") -or ($names -contains $null)) { throw "Unknown process" }
            if ($names -like "faceit*") {
                [Console]::Error.Write("FACEIT is running. Lanes will leave the mouse unchanged.")
                exit 3
            }
        } catch {
            [Console]::Error.Write("Unable to verify mouse protection. No curve was applied.")
            exit 3
        }
        $r.Item1.Activate()
    }
} catch {
    [Console]::Error.Write($_.Exception.Message); exit 1
}
