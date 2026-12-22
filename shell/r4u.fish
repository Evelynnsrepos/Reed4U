# fish completions for r4u
complete -c r4u -f
complete -c r4u -n __fish_use_subcommand -a sel -d 'Read highlighted text (again: stop)'
complete -c r4u -n __fish_use_subcommand -a clip -d 'Read the clipboard (again: stop)'
complete -c r4u -n __fish_use_subcommand -a stop -d 'Stop reading'
complete -c r4u -n __fish_use_subcommand -a pause -d 'Pause'
complete -c r4u -n __fish_use_subcommand -a resume -d 'Resume'
complete -c r4u -n __fish_use_subcommand -a status -d 'What is being read'
complete -c r4u -n __fish_use_subcommand -a quit -d 'Stop the background daemon'
complete -c r4u -n __fish_use_subcommand -a setup -d 'Clone your voice, choose voices'
complete -c r4u -n __fish_use_subcommand -a synth -d 'Raw PCM for other apps'
complete -c r4u -n __fish_use_subcommand -a extract -d 'PDF chapters as JSON'
complete -c r4u -n __fish_use_subcommand -F -d 'Read a file'
complete -c r4u -l pages -x -d 'PDF page range, e.g. 3-10'
