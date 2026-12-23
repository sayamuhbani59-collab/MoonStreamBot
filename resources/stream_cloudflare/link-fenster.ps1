# Zeigt den Stream-Link in einem kleinen Fenster an - fuer Leute, die KEIN Discord nutzen.
# Liest den Link aus "Aktueller Link.txt" und haelt ihn aktuell (auch wenn er sich aendert).
$ErrorActionPreference = 'SilentlyContinue'
$App = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $App
$LinkFile = Join-Path $Root 'Aktueller Link.txt'

# Nur ein Fenster gleichzeitig
$mutex = New-Object System.Threading.Mutex($false, 'Local\BrowserStreamLinkWindow')
try { if (-not $mutex.WaitOne(0)) { exit } } catch {}

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$form = New-Object Windows.Forms.Form
$form.Text = 'Dein Stream-Link'
$form.Size = New-Object Drawing.Size(600, 300)
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedSingle'
$form.MaximizeBox = $false
$form.BackColor = [Drawing.Color]::FromArgb(22, 22, 29)
$form.ForeColor = [Drawing.Color]::White
$form.TopMost = $true

function New-Label($text, $x, $y, $w, $h, $size, $color) {
    $l = New-Object Windows.Forms.Label
    $l.Text = $text; $l.Location = New-Object Drawing.Point($x, $y); $l.Size = New-Object Drawing.Size($w, $h)
    $l.Font = New-Object Drawing.Font('Segoe UI', $size)
    if ($color) { $l.ForeColor = $color }
    $form.Controls.Add($l); return $l
}

New-Label 'Schick diesen Link an deine Zuschauer:' 20 18 560 24 11 ([Drawing.Color]::FromArgb(180, 184, 200)) | Out-Null

$box = New-Object Windows.Forms.TextBox
$box.Location = New-Object Drawing.Point(20, 48)
$box.Size = New-Object Drawing.Size(545, 30)
$box.Font = New-Object Drawing.Font('Segoe UI', 13, [Drawing.FontStyle]::Bold)
$box.ReadOnly = $true
$box.BackColor = [Drawing.Color]::FromArgb(15, 15, 21)
$box.ForeColor = [Drawing.Color]::White
$box.BorderStyle = 'FixedSingle'
$form.Controls.Add($box)

$pwLabel = New-Label '' 20 92 560 24 11 ([Drawing.Color]::FromArgb(255, 213, 79))
$hint = New-Label 'Zum Kopieren: in das Feld klicken, dann Strg+A und Strg+C.' 20 126 560 22 9 ([Drawing.Color]::FromArgb(150, 154, 168))
$status = New-Label 'Warte auf den Link... (kann ein paar Sekunden dauern)' 20 160 560 48 10 ([Drawing.Color]::FromArgb(130, 200, 140))

$btn = New-Object Windows.Forms.Button
$btn.Text = 'Link markieren'
$btn.Location = New-Object Drawing.Point(20, 215)
$btn.Size = New-Object Drawing.Size(150, 34)
$btn.FlatStyle = 'Flat'
$btn.BackColor = [Drawing.Color]::FromArgb(124, 77, 255)
$btn.ForeColor = [Drawing.Color]::White
$btn.Add_Click({ $box.Focus(); $box.SelectAll() })
$form.Controls.Add($btn)

$closeBtn = New-Object Windows.Forms.Button
$closeBtn.Text = 'Schliessen'
$closeBtn.Location = New-Object Drawing.Point(445, 215)
$closeBtn.Size = New-Object Drawing.Size(120, 34)
$closeBtn.FlatStyle = 'Flat'
$closeBtn.BackColor = [Drawing.Color]::FromArgb(60, 60, 72)
$closeBtn.ForeColor = [Drawing.Color]::White
$closeBtn.Add_Click({ $form.Close() })
$form.Controls.Add($closeBtn)

$script:lastLink = ''
$script:offSince = $null
$timer = New-Object Windows.Forms.Timer
$timer.Interval = 1500
$timer.Add_Tick({
    $lines = @(Get-Content $LinkFile -ErrorAction SilentlyContinue)
    $first = if ($lines.Count -gt 0) { $lines[0].Trim() } else { '' }
    if ($first -like 'https://*') {
        $script:offSince = $null
        if ($first -ne $script:lastLink) {
            $script:lastLink = $first
            $box.Text = $first
            $pw = if ($lines.Count -gt 1) { $lines[1].Trim() } else { '' }
            $pwLabel.Text = $pw
            $status.Text = 'Dein Stream laeuft! Jeder mit dem Link kann im Browser zuschauen.'
            $form.TopMost = $true; $form.Activate(); $form.TopMost = $false
        }
    } elseif ($first) {
        # "Der Stream ist aus." o.ae.
        $box.Text = ''
        $pwLabel.Text = ''
        $status.Text = 'Der Stream ist beendet. Du kannst dieses Fenster schliessen.'
        if (-not $script:offSince) { $script:offSince = Get-Date }
        elseif (((Get-Date) - $script:offSince).TotalSeconds -ge 8) { $form.Close() }
    }
})
$timer.Start()

[void]$form.ShowDialog()
try { $mutex.ReleaseMutex() } catch {}
