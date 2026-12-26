#!/usr/bin/python3

import os, datetime, stat, subprocess
import config

today = datetime.datetime.today().strftime('%Y%m%d')
directory = "/home/ubuntu/prerecs/"

# Resampled copies live outside the prerecs directory. If we changed the originals, the hourly
# S3 sync would see a different file size and download them again.
resampled_directory = "/home/ubuntu/prerecs_48k/"
os.makedirs(resampled_directory, exist_ok=True)
for filename in os.listdir(resampled_directory):
    if not os.path.isfile(os.path.join(directory, filename)):
        os.remove(os.path.join(resampled_directory, filename))

def resample_to_48k(filepath):
    """Return the path of a 48k copy of filepath, or filepath itself if resampling fails"""
    resampled = os.path.join(resampled_directory, os.path.basename(filepath))
    source_mtime = int(os.path.getmtime(filepath))
    # The copy is given the original's modified time, so a match means it is still up to date
    if os.path.isfile(resampled) and int(os.path.getmtime(resampled)) == source_mtime:
        return resampled
    # Write to a temporary name so that a partial file is never played
    partial = resampled + ".partial"
    result = subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", filepath, "-map", "0:a:0",
                             "-ar", "48000", "-c:a", "libmp3lame", "-b:a", "320k", "-f", "mp3", partial])
    if result.returncode != 0:
        print("Resampling failed, using the original file: " + filepath)
        return filepath
    os.utime(partial, (source_mtime, source_mtime))
    os.replace(partial, resampled)
    return resampled

written_liqs = set()
for filename in os.listdir(directory):
    if filename.endswith(".mp3"): 
        filepath = os.path.join(directory, filename)
        # Is file name representing a time in the past?
        fileyear = filename[:4]
        filemnth = filename[4:6]
        filedate = filename[6:8]
        filehour = filename[9:11]
        filemins = filename[11:13]
        fileplay = datetime.datetime(int(fileyear),int(filemnth),int(filedate),int(filehour),int(filemins))
        if fileplay < datetime.datetime.now():
          continue
        
        cronexp = filemins + " " + filehour + " " + filedate + " " + filemnth + " * "

        # What is the file duration?
        filedur_cmd = 'mp3info -p "%S" ' + filepath + ' > /tmp/duration.txt'
        os.system(filedur_cmd)
        f = open("/tmp/duration.txt", "r")
        filedur = f.read()
        filedur = float(filedur)

        # Set the max_duration to a limited amount
        if filedur < 13000:
           maxdur = 12592.0
           fadeout_dur = 12592
        if filedur < 11000:
           maxdur = 10725.0
           fadeout_dur = 10712
        if filedur < 9120:
           maxdur = 8992.0
           fadeout_dur = 8992
        if filedur < 8000:
           maxdur = 7125.0
           fadeout_dur = 7112
        if filedur < 6000:
           maxdur = 5392.0
           fadeout_dur = 5392
        if filedur < 4000:
           maxdur = 3525.0
           fadeout_dur = 3512
        if filedur < 2000:
           maxdur = 1792.0
           fadeout_dur = 1792

        if filedur < 2000:
           if os.path.isfile(directory + fileyear + filemnth + filedate + "_" + filehour + "00_joined.mp3"):
               # The hour has two 30 min programmes which are already joined, so we need to schedule that instead of this original file
               continue		   

        # What is the sample rate? If 44.1k, we need to resample the file to 48k
        # Only do this for programmes due soon, so there is little to resample before the top of the hour.
        # Later programmes are scheduled with the original file for now, and resampled by a later hourly run.
        if fileplay < datetime.datetime.now() + datetime.timedelta(hours=2):
            samplerate = subprocess.run(["mp3info", "-p", "%Q", filepath], stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()
            if samplerate == "44100":
                filepath = resample_to_48k(filepath)

        # Write the liquidsoap for the file
        ls = "settings.frame.audio.samplerate.set(48000)\nsettings.frame.audio.channels.set(2)\n"
        ls = ls + "source = once(single(\"" + filepath + "\"));\ndef cue_meta(m) =\n        [(\"liq_cue_in\",\"0\"),(\"liq_cue_out\",\"" + str(fadeout_dur) + "\")]\nend\nsource = map_metadata(cue_meta,source)\nsource = fade.out(cue_cut(source))\n"
        ls = ls + "output.icecast(%opus(vbr=\"none\",application=\"audio\",bitrate=256,stereo,signal=\"music\"), host=\"" + config.icehost + "\", port=" + config.iceport + ", password=\"" + config.icepass + "\", mount=\"" + config.icemount + "\", fallible=true, on_stop=shutdown, max_duration(" + str(maxdur) + ",source))\n"
        ls = ls + "output.dummy(blank())"

        lsfile = open("/home/ubuntu/prerecs/" + filename + ".liq","w")
        lsfile.write(ls)
        lsfile.close()
        st = os.stat("/home/ubuntu/prerecs/" + filename + ".liq")
        os.chmod("/home/ubuntu/prerecs/" + filename + ".liq", st.st_mode | stat.S_IEXEC)
        written_liqs.add(filename + ".liq")

        continue
    else:
        continue

# Remove liquidsoap files for upcoming slots that we didn't just write. Their programme has been moved, removed
# or joined into a full hour since an earlier run, and liquidsoap-playout.sh could play them by mistake.
# Leave past slots alone, as one of them may be playing now. The daily tidy-old-liqs timer clears those.
time_now = datetime.datetime.now().strftime("%Y%m%d_%H%M")
for filename in os.listdir(directory):
    if filename.endswith(".mp3.liq") and filename[:13] > time_now and filename not in written_liqs:
        print("Removing out of date liquidsoap file: " + filename)
        os.remove(os.path.join(directory, filename))
