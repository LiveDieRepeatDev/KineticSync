Name:           kineticsync
Version:        1.0.7
Release:        1%{?dist}
Summary:        Sync KineticWE and Noctalia settings across machines with GitHub
License:        MIT
URL:            https://github.com/LiveDieRepeatDev/KineticSync
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch

BuildRequires:  python3-devel
BuildRequires:  python3-setuptools
BuildRequires:  python3-pip
BuildRequires:  python3-wheel

Requires:       python3
Requires:       python3-pyside6
Requires:       git
Requires:       gh

%description
KineticSync backs up KineticWE keybinds and settings, plus Noctalia settings
and local plugin folders, to a private GitHub repository and restores them
on another machine.

%prep
%setup -q -n KineticSync-%{version}

%build
python3 -m pip wheel --no-deps --wheel-dir dist .

%install
python3 -m pip install --no-deps --no-index --find-links dist --root %{buildroot} --prefix %{_prefix} %{name}
install -Dpm644 packaging/kineticsync.desktop %{buildroot}%{_datadir}/applications/kineticsync.desktop
install -Dpm644 packaging/kineticsync-applet.desktop %{buildroot}%{_sysconfdir}/xdg/autostart/kineticsync-applet.desktop
install -Dpm644 packaging/kineticsync-applet.service %{buildroot}/usr/lib/systemd/user/kineticsync-applet.service
for size in 16 22 24 32 48 64 128 256 512; do
  install -Dpm644 packaging/icons/hicolor/${size}x${size}/apps/kineticsync.png \
    %{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps/kineticsync.png
done

%files
%license LICENSE
%doc README.md
%{_bindir}/kineticsync
%{_prefix}/lib/python%{python3_version}/site-packages/kineticsync
%{_prefix}/lib/python%{python3_version}/site-packages/kineticsync-*.dist-info
%{_datadir}/applications/kineticsync.desktop
%{_sysconfdir}/xdg/autostart/kineticsync-applet.desktop
/usr/lib/systemd/user/kineticsync-applet.service
%{_datadir}/icons/hicolor/*/apps/kineticsync.png

%changelog
* Wed Dec 30 2026 LiveDieRepeatDev <calebwarta@icloud.com> - 1.0.7-1
- Add the tray applet, pause automatic sync, and set the sync interval

* Wed Dec 30 2026 LiveDieRepeatDev <calebwarta@icloud.com> - 1.0.6-1
- Host oversized Nix cache files on the GitHub release

* Wed Dec 30 2026 LiveDieRepeatDev <calebwarta@icloud.com> - 1.0.5-1
- Publish the Nix package without the oversized Qt WebEngine cache files

* Wed Dec 30 2026 LiveDieRepeatDev <calebwarta@icloud.com> - 1.0.4-1
- Fix the Nix package icon install

* Wed Dec 30 2026 LiveDieRepeatDev <calebwarta@icloud.com> - 1.0.3-1
- Follow the Noctalia palette, add backup choices, and install the program icon

* Tue Dec 29 2026 LiveDieRepeatDev <calebwarta@icloud.com> - 1.0.2-1
- Initial package
