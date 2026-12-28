{
  description = "Read4U: high-quality, on-device screen reader (r4u)";

  inputs.nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAll = f: nixpkgs.lib.genAttrs systems (s: f nixpkgs.legacyPackages.${s});
      rx6000 = builtins.readFile ./shell/rx6000.sh;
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
            pkgs.ffmpeg-headless  # recordings from phones (m4a), for cloning
            pkgs.libarchive  # comics in RAR and 7z files (bsdtar)
            (pkgs.tesseract.override { enableLanguages = [ "eng" "deu" "spa" "fra" "ita" "por" "hin" "jpn" "chi_sim" ]; }) ];
          text = ''
            # manylinux wheels (torch, sounddevice) look for these libraries in the usual places
            export LD_LIBRARY_PATH="${pkgs.lib.makeLibraryPath [ pkgs.stdenv.cc.cc.lib pkgs.zlib pkgs.portaudio ]}''${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
            export READ4U_OPENDYSLEXIC="${pkgs.open-dyslexic}/share/fonts/opentype/OpenDyslexic-Regular.otf"
            READ4U_SOURCE=${self}
            ${rx6000}
            ${builtins.readFile ./shell/start.sh}
          '';
        };
      });

      # Home Manager: puts r4u on PATH and fish completions in place.
      homeManagerModules.default = { pkgs, ... }: {
        home.packages = [ self.packages.${pkgs.stdenv.hostPlatform.system}.default ];
        xdg.desktopEntries.read4u = {
          name = "Read4U";
          comment = "Reads text, books and web pages to you";
          exec = "r4u setup %f";
          # "Open with" in a file manager. No text/html, or a system without a default browser may pick Read4U for links
          mimeType = [ "application/pdf" "application/epub+zip" "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            "application/vnd.comicbook+zip" "application/vnd.comicbook-rar" ];
          actions = {
            voices = { name = "Choose your voice"; exec = "r4u voices"; };
            sel = { name = "Read the marked text, or stop"; exec = "r4u sel"; };
            clip = { name = "Read the copied text, or stop"; exec = "r4u clip"; };
          };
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
