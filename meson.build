project(
  'noteboard',
  version: '1.0.0',
  meson_version: '>= 0.62.0',
  default_options: [
    'warning_level=2',
  ],
)

pymod = import('python')
python = pymod.find_installation('python3', required: true)

app_id = 'org.example.Noteboard'
pkgdatadir = join_paths(get_option('prefix'), get_option('datadir'), meson.project_name())

# Install SQL migrations
install_subdir(
  'data/migrations',
  install_dir: pkgdatadir,
)

# Install desktop entry
configure_file(
  input: 'data/org.example.Noteboard.desktop.in',
  output: app_id + '.desktop',
  copy: true,
  install: true,
  install_dir: join_paths(get_option('datadir'), 'applications'),
)

# Install Python package sources
install_subdir(
  'src/noteboard',
  install_dir: python.get_install_dir(),
)

# Install launcher executable
launcher_conf = configuration_data()
launcher_conf.set('PYTHON', python.full_path())
launcher_conf.set('PKGDATADIR', pkgdatadir)

configure_file(
  input: 'data/noteboard.in',
  output: 'noteboard',
  configuration: launcher_conf,
  install: true,
  install_dir: get_option('bindir'),
  install_mode: 'rwxr-xr-x',
)
