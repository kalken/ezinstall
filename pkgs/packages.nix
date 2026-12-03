# Wraps each tool's plain shell script (in this directory) as a
# writeShellApplication derivation - keeps the actual bash in real .sh files
# (editable/shellcheck-able on their own) while still getting
# writeShellApplication's PATH-wrapping and shellcheck-at-build-time. The
# graphical ones are Python files instead, run by gtkApp below.
{ pkgs }:
let
  # The graphical tools are Python scripts (ezNAME.py here) drawing GTK3
  # windows through PyGObject. Python and GTK3 are in the ISO already
  # (Firefox, GParted), so this adds about 2 MiB; zenity, yad and iwgtk each
  # pull in GTK4/GStreamer or WebKitGTK and put the ISO over 2 GiB.
  python = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);
  typelibs = pkgs.lib.makeSearchPath "lib/girepository-1.0" (
    with pkgs;
    [
      glib.out
      gtk3
      pango.out
      gdk-pixbuf
      atk
      harfbuzz
      gobject-introspection.out
    ]
  );
  gtkApp =
    name: runtimeInputs: env:
    pkgs.writeShellApplication {
      inherit name runtimeInputs;
      runtimeEnv = {
        GI_TYPELIB_PATH = typelibs;
      }
      // env;
      text = ''exec ${python.interpreter} ${./. + "/${name}.py"} "$@"'';
    };
in
{
  # Small reusable confirmation prompt: echoes the given message, then asks
  # Y/n (default yes) whether to continue. Exit status reflects the answer,
  # so callers use it as `ezdialog "..." && command` or in an `if`.
  ezdialog = pkgs.writeShellApplication {
    name = "ezdialog";
    text = builtins.readFile ./ezdialog.sh;
  };

  # Resolution picker (the Ezmenu's "Resolution" button): the modes the
  # connected display reports, set via xrandr on the first connected output
  # (eDP-1, HDMI-1, Virtual-1 in a VM, ...). "ezresolution WIDTHxHEIGHT"
  # sets one directly, without a window.
  ezresolution = gtkApp "ezresolution" [ pkgs.xrandr ] { };

  # Generates hardware-configuration.nix for whatever's mounted at /mnt, into
  # /etc/nixos (where eznix edits the config being installed) - pass
  # --no-filesystems to skip fileSystems/swapDevices (e.g. when disko already
  # owns disk layout). Exposed as two eznix buttons ("with disks" / "without
  # disks") rather than being run automatically by ezpartition/ezinstall, so
  # it's always an explicit choice.
  ezhwconfig = pkgs.writeShellApplication {
    name = "ezhwconfig";
    runtimeInputs = with pkgs; [
      util-linux
      nix
    ];
    text = builtins.readFile ./ezhwconfig.sh;
  };

  # Guided disk setup: partitions a whole disk (GPT: ESP + optional swap +
  # root), formats it, and mounts the result at /mnt so ezinstall has
  # something to install onto. Asks interactively for the target disk, swap
  # size, and whether to LUKS-encrypt the root partition (mapper name
  # defaults to "rootfs_luks" when encrypted, e.g. to match a
  # `systemd-ask-password --keyname=rootfs_luks` remote-unlock setup). Not
  # the only way to prepare a disk — GParted and a plain shell (disko,
  # manual parted/mkfs) are still available for anything this doesn't cover
  # (multi-disk, existing partitions, btrfs subvolumes...).
  ezpartition = pkgs.writeShellApplication {
    name = "ezpartition";
    runtimeInputs = with pkgs; [
      util-linux
      parted
      dosfstools
      e2fsprogs
      cryptsetup
      gnugrep
      gnused
      gawk
      coreutils
    ];
    text = builtins.readFile ./ezpartition.sh;
  };

  # Checks that the flake at /etc/nixos (or --flake DIR) evaluates: every
  # nixosConfigurations entry, or the hosts named, down to the system's
  # derivation, building nothing. Run before partitioning by the ezvm
  # template's "Install this setup (Guided)" button, so a broken setup stops
  # there and not halfway through nixos-install.
  ezvalidate = pkgs.writeShellApplication {
    name = "ezvalidate";
    runtimeInputs = with pkgs; [
      nix
      jq
    ];
    text = builtins.readFile ./ezvalidate.sh;
  };

  # Wi-Fi picker (the Ezmenu's "Wi-Fi" button): networks iwd sees, a password
  # box when one is needed, and connect.
  ezwifi = gtkApp "ezwifi" [ pkgs.iwd ] { };

  # Keyboard layout picker (the Ezmenu's "Keyboard layout" button): every
  # layout in xkeyboard-config's list, searchable, and its variants.
  ezkeyboard = gtkApp "ezkeyboard" [ pkgs.setxkbmap ] {
    XKB_RULES = "${pkgs.xkeyboard-config}/share/X11/xkb/rules/base.lst";
  };

  # The only job of this script: install whatever NixOS system is described
  # by the files currently at /etc/nixos — flake-based or classic
  # configuration.nix — onto whatever's mounted at /mnt.
  # Partitioning/formatting/mounting is out of scope here: do that however
  # fits the config you loaded (ezpartition, disko, GParted, manual
  # parted/mkfs, etc.) before clicking this. Safe to re-run after fixing a
  # config error — it never touches partitioning.
  ezinstall = pkgs.writeShellApplication {
    name = "ezinstall";
    runtimeInputs = with pkgs; [
      util-linux
      nix
      jq
    ];
    text = builtins.readFile ./ezinstall.sh;
  };
}
