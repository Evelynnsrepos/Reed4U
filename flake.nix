{
  description = "Read4U: high-quality, on-device screen reader (r4u)";

  inputs.nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAll = f: nixpkgs.lib.genAttrs systems (s: f nixpkgs.legacyPackages.${s});
      # RX 6000 cards (gfx103x) run ROCm's gfx1030 code, but most aren't on its list; newer cards must not get this
      rx6000 = ''
        if grep -qs "gfx_target_version 1003" /sys/class/kfd/kfd/topology/nodes/*/properties; then
          export HSA_OVERRIDE_GFX_VERSION="''${HSA_OVERRIDE_GFX_VERSION:-10.3.0}"
        fi
      '';
    in {
      # shortcut: uv installs the locked PyPI wheels (torch, kokoro) into ~/.cache/read4u on first
      # run instead of building them with Nix, the same way ai.nix runs aider-mcp-server. Package
      # them in Nix if kokoro ever lands in nixpkgs.
      packages = forAll (pkgs: {
        default = pkgs.writeShellApplication {
          name = "r4u";
          # grim + tesseract: `r4u look` (hover to read) photographs the screen and finds the text on it;
          # libnotify: notify-send, for a read that failed
          runtimeInputs = [ pkgs.uv pkgs.wl-clipboard pkgs.xclip pkgs.grim pkgs.libnotify
            (pkgs.tesseract.override { enableLanguages = [ "eng" "deu" "spa" "fra" "ita" "por" "hin" "jpn" "chi_sim" ]; }) ];
          text = ''
            # manylinux wheels (torch, sounddevice) look for these libraries in the usual places
            export LD_LIBRARY_PATH="${pkgs.lib.makeLibraryPath [ pkgs.stdenv.cc.cc.lib pkgs.zlib pkgs.portaudio ]}''${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
            export UV_PROJECT_ENVIRONMENT="''${XDG_CACHE_HOME:-$HOME/.cache}/read4u/venv"
            export READ4U_OPENDYSLEXIC="${pkgs.open-dyslexic}/share/fonts/opentype/OpenDyslexic-Regular.otf"
            ${rx6000}
            # READ4U_EXTRA=voxcpm (or chatterbox, qwen) adds a studio engine, "voxcpm rocm" runs it on an AMD GPU
            extras=()
            # the fast German voice, unless chatterbox is wanted: they need different numpy versions
            case " ''${READ4U_EXTRA:-} " in *" chatterbox "*) ;; *) extras+=(--extra pocket) ;; esac
            for e in ''${READ4U_EXTRA:-}; do extras+=(--extra "$e"); done
            exec uv run --quiet --frozen --no-dev --python 3.12 "''${extras[@]}" --project ${self} r4u "$@"
          '';
        };
      });

      # Home Manager: puts r4u on PATH and fish completions in place.
      homeManagerModules.default = { pkgs, ... }: {
        home.packages = [ self.packages.${pkgs.stdenv.hostPlatform.system}.default ];
        xdg.desktopEntries.read4u = {
          name = "Read4U voices";
          comment = "High-quality, on-device screen reader";
          exec = "r4u setup";
          icon = "audio-input-microphone";
          categories = [ "Utility" "Accessibility" ];
        };
        xdg.configFile."fish/completions/r4u.fish".source = ./shell/r4u.fish;
      };

      devShells = forAll (pkgs: {
        default = pkgs.mkShell {
          packages = [ pkgs.uv pkgs.portaudio ];
          LD_LIBRARY_PATH = pkgs.lib.makeLibraryPath [ pkgs.stdenv.cc.cc.lib pkgs.zlib pkgs.portaudio ];
          shellHook = rx6000;
        };
      });
    };
}
