{
  description = "Read4U: natural AI screen reader (r4u)";

  inputs.nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAll = f: nixpkgs.lib.genAttrs systems (s: f nixpkgs.legacyPackages.${s});
    in {
      # shortcut: uv installs the locked PyPI wheels (torch, kokoro) into ~/.cache/read4u on first
      # run instead of building them with Nix, the same way ai.nix runs aider-mcp-server. Package
      # them in Nix if kokoro ever lands in nixpkgs.
      packages = forAll (pkgs: {
        default = pkgs.writeShellApplication {
          name = "r4u";
          runtimeInputs = [ pkgs.uv pkgs.wl-clipboard pkgs.xclip ];
          text = ''
            # manylinux wheels (torch, sounddevice) look for these libraries in the usual places
            export LD_LIBRARY_PATH="${pkgs.lib.makeLibraryPath [ pkgs.stdenv.cc.cc.lib pkgs.zlib pkgs.portaudio ]}''${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
            export UV_PROJECT_ENVIRONMENT="''${XDG_CACHE_HOME:-$HOME/.cache}/read4u/venv"
            # READ4U_EXTRA=voxcpm (or chatterbox, qwen) adds a studio engine; see `r4u bench`
            exec uv run --quiet --frozen --no-dev --python 3.12 ''${READ4U_EXTRA:+--extra "$READ4U_EXTRA"} --project ${self} r4u "$@"
          '';
        };
      });

      # Home Manager: puts r4u on PATH and fish completions in place.
      homeManagerModules.default = { pkgs, ... }: {
        home.packages = [ self.packages.${pkgs.stdenv.hostPlatform.system}.default ];
        xdg.desktopEntries.read4u = {
          name = "Read4U voices";
          comment = "Clone your voice and choose who reads what";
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
        };
      });
    };
}
