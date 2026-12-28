"""Adapt the selection rules of the pinned upstream downloadIsisData script."""
def select(body):
    # rclone uses the first matching rule. In particular the default
    # '+ calibration/**' otherwise wins over every user-supplied pattern.
    start=body.index('    if args.filter:',body.index('def create_rclone_arguments('))
    end=body.index('    extra_args = [f"{mission_name}:"',start)
    if "filter_list.extend(includes)" not in body[start:end] or "if args.no_kernels:" not in body[start:end]:
        raise ValueError('Review upstream rclone filters')
    body=body[:start]+'''    # Keep per-call filters local, even when downloading several missions.
    # Explicit exclusions precede include patterns. A positive selection
    # replaces the default set and cannot implicitly add calibration data.
    rules = []
    if parsedArgs.no_kernels:
        rules.extend("- " + folder + "/**" for folder in
                     ("kernels", "ck", "ek", "fk", "ik", "iak", "lsk", "mk",
                      "pck", "sclk", "spk", "tspk", "dsk"))
    for pattern in (parsedArgs.filter or []) + (parsedArgs.exclude or []):
        if not pattern.strip():
            raise ValueError("Empty exclusion pattern")
        rules.append("- " + pattern.replace(chr(92), "/"))
    if parsedArgs.include:
        for pattern in parsedArgs.include:
            if not pattern.strip():
                raise ValueError("Empty include pattern")
            rules.append("+ " + pattern.replace(chr(92), "/"))
        rules.append("- *")
    else:
        rules.extend(filter_list)
    filter_args = [f"--filter={item}" for item in rules]
'''+body[end:]
    replacements=[
        ('        supported_missions.remove("legacybase")\n        supported_missions.remove("isistestdata")',
         '        supported_missions = [s for s in supported_missions if s not in ("legacybase", "isistestdata")]'),
        ('    if not mission in supported_missions and mission.upper() not in ("ALL", "LEGACYBASE"):',
         '    if mission.upper() == "LEGACYBASE":\n        mission = "legacybase"\n    if mission not in supported_missions and mission.upper() != "ALL":'),
        ('Additional filters for files','Additional exclusion patterns. Repeat the option to add patterns.'),
        ('files and patterns to include while downloading','Only download matching files. Exclusions take priority.'),
        ('help=\'files and patterns to ignore while downloading\', default="copy"',
         'help=\'rclone operation (default: copy)\', default="copy"'),
        ('    log.debug(f"Using config: {cfg_path}")','    log.debug("Using the selected rclone configuration")'),
        ('    log.debug("args: ", args)\n    log.debug("Additional Args:", *kwargs)',
         '    log.debug("Mission %s, command %s", args.mission, args.command)'),
        ('                  "--track-renames",\n',''),
        ('    extra_args.extend(filter_args)',
         '    if parsedArgs.command in ("ls", "lsd", "size"):\n        extra_args.pop(1)\n    if parsedArgs.command == "sync":\n        extra_args.append("--track-renames")\n    extra_args.extend(filter_args)')]
    for before,after in replacements:
        if body.count(before)!=1:raise ValueError('Review downloadIsisData '+before)
        body=body.replace(before,after)
    if body.count("nargs='*'")!=3:raise ValueError('Review filter arguments')
    return body.replace("nargs='*'", "nargs='+', action='extend'")

def windows_process(body):
    """Keep argv[0] stable, passing the absolute PE to CreateProcess separately."""
    start=body.index('def call_subprocess(')
    end=body.index('def create_rclone_arguments(',start)
    old=body[start:end]
    assert old.count('return call_subprocess(')==2 and old.count('subprocess.Popen(')==1
    return body[:start]+r'''def call_subprocess(command, redirect_stdout=True, redirect_stderr=False):
    stdout = subprocess.PIPE if redirect_stdout else None
    stderr = subprocess.PIPE if redirect_stderr else None
    if command[0] == "rclone":
        executable = str(Path(__file__).resolve().parent / "rclone.exe")
    else:
        executable = which(command[0])
    if not executable or not Path(executable).is_file():
        raise ProcessLookupError(f"{command[0]} is not installed.")
    log.debug("Running %s", Path(executable).name)
    with subprocess.Popen(command, executable=executable, stdout=stdout, stderr=stderr) as proc:
        result = proc.communicate()
        if proc.returncode:
            # Additional options may contain credentials. Do not log argv.
            raise subprocess.CalledProcessError(proc.returncode, command[:2], *result)
        return result


def rclone(command, config=None, extra_args=(), redirect_stdout=True, redirect_stderr=False):
    def invoke(filename):
        args = ["rclone", command, f"--config={filename}", *extra_args]
        return call_subprocess(args, redirect_stdout, redirect_stderr)
    if config is None:
        config = find_conf()
    if isinstance(config, os.PathLike):
        return invoke(Path(config).resolve(strict=True))
    if "\n" not in config and "\r" not in config and path.isfile(config):
        return invoke(config)
    # A second process on Windows must be able to open the file. Drop our
    # write handle first and remove the entire private directory on failure.
    with tempfile.TemporaryDirectory(prefix="isis-rclone-") as folder:
        filename = Path(folder) / "rclone.conf"
        filename.write_text(config, encoding="utf-8", newline="")
        return invoke(filename)


'''+body[end:]
