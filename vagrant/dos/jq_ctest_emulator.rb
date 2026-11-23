#!/usr/bin/env ruby
# frozen_string_literal: true

# CMake CROSSCOMPILING_EMULATOR wrapper for running compiled 32-bit DOS jq.exe
# inside Microsoft MS-DOS (1.25, 2.0, 4.0) and FreeDOS QEMU/Vagrant guests.
# Caches uploaded JQ.EXE by SHA-256 and stages complex jq filter expressions
# via a temporary JQFLT.JQ file so COMMAND.COM does not misinterpret pipes.

require "digest"
require "fileutils"
require "tempfile"

bento_candidates = [
  ENV["BENTO_LIB_DIR"],
  File.expand_path("../../../bento/lib", __dir__),
  File.expand_path("../../../../bento/lib", __dir__)
].compact
bento_candidates.each do |dir|
  $LOAD_PATH.unshift(dir) if File.directory?(dir) && !$LOAD_PATH.include?(dir)
end

vagrantfile_p = File.expand_path("Vagrantfile", __dir__)
load vagrantfile_p if !defined?(MSDOSOpenWatcomCI) && File.exist?(vagrantfile_p)

exe_path = ARGV.shift
abort("Usage: jq_ctest_emulator.rb <dos-exe> [args...]") unless exe_path && File.exist?(exe_path)

bs          = [92].pack("C")
dos_flavor  = (ENV["DOS_FLAVOR"] || "msdos").downcase
dos_ver     = ENV["DOS_VERSION"] || (dos_flavor == "msdos" ? "4.0" : "1.3")
serial_host = ENV["DOS_SERIAL_HOST"] || ENV["MSDOS_SERIAL_HOST"] || ENV["FREEDOS_SERIAL_HOST"] || "127.0.0.1"
serial_port = (ENV["DOS_SERIAL_PORT"] || ENV["MSDOS_SERIAL_PORT"] || ENV["FREEDOS_SERIAL_PORT"] || (dos_flavor == "msdos" ? "2324" : "2323")).to_i
is_v4       = (dos_flavor != "msdos") || dos_ver.to_s.start_with?("4")
cache_dir   = File.join(File.dirname(File.expand_path(exe_path)), ".dos_guest_cache")
FileUtils.mkdir_p(cache_dir)

if dos_flavor == "msdos"
  require "bento/vagrant_msdos"
  cfg = Bento::VagrantMsdos::Config.new
  cfg.host = serial_host
  cfg.port = serial_port
  cfg.dos_version = dos_ver
  cfg.finalize!
  vm_s   = Struct.new(:communicator, :guest).new(:msdos, :msdos)
  conf_s = Struct.new(:vm, :msdos).new(vm_s, cfg)
  mach_s = Struct.new(:config, :data_dir).new(conf_s, nil)
  comm   = Bento::VagrantMsdos::Communicator.new(mach_s)
else
  require "bento/vagrant_freedos"
  cfg = Bento::VagrantFreedos::Config.new
  cfg.host = serial_host
  cfg.port = serial_port
  cfg.finalize!
  vm_s   = Struct.new(:communicator, :guest).new(:freedos, :freedos)
  conf_s = Struct.new(:vm, :freedos).new(vm_s, cfg)
  mach_s = Struct.new(:config, :data_dir).new(conf_s, nil)
  comm   = Bento::VagrantFreedos::Communicator.new(mach_s)
end

begin
  raw_stem = File.basename(exe_path, ".*").upcase.gsub(/[^A-Z0-9_]/, "")[0, 8]
  raw_stem = "DOSTEST" if raw_stem.empty?
  dos_name = "#{raw_stem}.EXE"
  dos_dir  = is_v4 ? "C:#{bs}TEMP" : "C:"
  dos_path = "#{dos_dir}#{bs}#{dos_name}"
  cmd_exe  = is_v4 ? dos_path : dos_name

  if is_v4
    comm.execute("IF NOT EXIST C:#{bs}TEMP#{bs}NUL MKDIR C:#{bs}TEMP", error_check: false)
  end

  dos32a_stamp = File.join(cache_dir, "DOS32A.stamped")
  unless File.exist?(dos32a_stamp)
    if ENV["DOS_TARGET_ARCH"].to_s.upcase != "I386" && ENV["WATCOM"]
      d32_src = [
        File.join(ENV["WATCOM"], "binw", "dos32a.exe"),
        File.join(ENV["WATCOM"], "binw", "DOS32A.EXE")
      ].find { |p| File.file?(p) }
      if d32_src
        raw_d32 = File.binread(d32_src)
        d32_bytes = is_v4 ? raw_d32 : MSDOSOpenWatcomCI.patch_dos32a_for_legacy_dos(raw_d32)
        dest_d32 = is_v4 ? "C:#{bs}BENTO#{bs}DOS32A.EXE" : "C:#{bs}DOS32A.EXE"
        Tempfile.create(["dos32a_staged", ".exe"]) do |tf|
          tf.binmode
          tf.write(d32_bytes)
          tf.flush
          comm.fast_upload_file!(tf.path, dest_d32)
        end
      end
    end
    File.write(dos32a_stamp, "ok")
  end

  exe_sha = Digest::SHA256.file(exe_path).hexdigest
  stamp_file = File.join(cache_dir, "#{dos_name}.sha256")
  unless File.exist?(stamp_file) && File.read(stamp_file).strip == exe_sha
    comm.fast_upload_file!(exe_path, dos_path)
    File.write(stamp_file, exe_sha)
  end

  dos_args = []
  filter_staged = false
  ARGV.each do |arg|
    is_complex_filter = (%w[| " ' { } [ ]].any? { |c| arg.include?(c) } || arg.include?(" "))
    if raw_stem == "JQ" && !filter_staged && !arg.start_with?("-") && is_complex_filter
      flt_upload = "#{dos_dir}#{bs}JQFLT.JQ"
      flt_arg    = is_v4 ? flt_upload : "JQFLT.JQ"
      Tempfile.create(["jqflt", ".jq"]) do |tf|
        tf.binmode
        tf.write(arg + [13, 10].pack("C*"))
        tf.flush
        comm.fast_upload_file!(tf.path, flt_upload)
      end
      dos_args << "-f" << flt_arg
      filter_staged = true
    else
      dos_args << arg
    end
  end

  arg_str = dos_args.join(" ")
  dos32a_bin = is_v4 ? "C:#{bs}BENTO#{bs}DOS32A.EXE" : "DOS32A.EXE"
  run_line = arg_str.empty? ? "#{dos32a_bin} #{cmd_exe}" : "#{dos32a_bin} #{cmd_exe} #{arg_str}"

  captured = +""
  exit_code = comm.execute(run_line, error_check: false) do |_type, data|
    captured << data
    $stdout.print(data)
    $stdout.flush
  end
  if captured.include?("DOS/32A fatal") || captured.include?("DOS/32A run-time") || captured.include?("Program too big")
    exit(1)
  end
  exit(exit_code.to_i)
ensure
  comm.send(:close_socket) if defined?(comm) && comm && comm.respond_to?(:close_socket, true)
end
