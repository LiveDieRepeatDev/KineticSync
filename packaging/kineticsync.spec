Name:           kineticsync
Version:        1.0.2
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
Requires:       python3-gobject
Requires:       gtk4
Requires:       libadwaita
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

%files
%license LICENSE
%doc README.md
%{_bindir}/kineticsync
%{_prefix}/lib/python%{python3_version}/site-packages/kineticsync
%{_prefix}/lib/python%{python3_version}/site-packages/kineticsync-*.dist-info
%{_datadir}/applications/kineticsync.desktop

%changelog
* Tue Dec 29 2026 LiveDieRepeatDev <calebwarta@icloud.com> - 1.0.2-1
- Initial package
