# Read4U for PowerShell. Add `Import-Module <path to>\Read4U.psm1` to $PROFILE.
# Tab completion for r4u, and Out-Read4U to read any command's output aloud:
#   Get-Content notes.md | Out-Read4U        Get-Help Get-Process | Out-Read4U

$Read4UCommands = [ordered]@{
    sel = 'Read highlighted text (again: stop)'; clip = 'Read the clipboard (again: stop)'
    stop = 'Stop reading'; pause = 'Pause'; resume = 'Resume'; status = 'What is being read'
    quit = 'Stop the background daemon'; setup = 'Open the Read4U window'; voices = 'Hear every voice and choose one'
    next = 'Skip to the next sentence'; back = 'Hear the last sentence again'; speed = 'Reading speed: 0.5 to 4, + or -'
    comic = 'Read a comic or manga'
    add = 'Read this next'; queue = 'What is waiting to be read'; save = 'Save a file, link or text as audio'
    sleep = 'Sleep timer: minutes, end (of the chapter), off'; pronounce = 'Say a word your way'
    use = 'Switch voice now (no name: list)'; device = 'Run voices on auto, gpu or cpu'
    quality = 'How much time voices may take'; threads = 'Processor threads for the voices (0: automatic)'
    tray = 'Tray icon and hotkeys'; synth = 'Raw PCM for other apps'; extract = 'Book chapters as JSON'
}

Register-ArgumentCompleter -Native -CommandName r4u -ScriptBlock {
    param($word, $ast, $cursor)
    if ($ast.CommandElements.Count -gt 2 -or ($ast.CommandElements.Count -eq 2 -and $word -eq '')) {
        if ($ast.CommandElements[1].Value -eq 'device') {
            'auto', 'gpu', 'cpu' | Where-Object { $_ -like "$word*" } |
                ForEach-Object { [System.Management.Automation.CompletionResult]::new($_) }
        }
        if ($ast.CommandElements[1].Value -eq 'quality') {
            'auto', 'best', 'balanced', 'fast' | Where-Object { $_ -like "$word*" } |
                ForEach-Object { [System.Management.Automation.CompletionResult]::new($_) }
        }
        if ($ast.CommandElements[1].Value -eq 'tray') {
            '--autostart', '--no-autostart' | Where-Object { $_ -like "$word*" } |
                ForEach-Object { [System.Management.Automation.CompletionResult]::new($_) }
        }
        return  # otherwise files, from PowerShell's default completion
    }
    $Read4UCommands.GetEnumerator() | Where-Object { $_.Key -like "$word*" } | ForEach-Object {
        [System.Management.Automation.CompletionResult]::new($_.Key, $_.Key, 'ParameterValue', $_.Value)
    }
}

function Out-Read4U {
    <# .SYNOPSIS Reads the pipeline's text aloud with Read4U. #>
    $text = $input | Out-String
    $OutputEncoding = [System.Text.UTF8Encoding]::new($false)  # Windows PowerShell 5.1 sends ASCII otherwise
    $text | r4u
}

Export-ModuleMember -Function Out-Read4U
