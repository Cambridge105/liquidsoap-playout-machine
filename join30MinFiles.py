#!/usr/bin/python3

import os, datetime, stat, subprocess
today = datetime.datetime.today().strftime('%Y%m%d')
directory = "/home/ubuntu/prerecs/"

def get_samplerate(path):
    return subprocess.run(["mp3info", "-p", "%Q", path], stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()

def join_as_48k(firstfile, secondfile, joinedfile):
    """Join two files with different sample rates, re-encoding both to 48k stereo"""
    # Write elsewhere first, so that makeSchedule.py never sees a partial file
    partial = "/home/ubuntu/joined.partial"
    audioformat = "aformat=sample_rates=48000:channel_layouts=stereo"
    joinfilter = "[0:a:0]" + audioformat + "[a];[1:a:0]" + audioformat + "[b];[a][b]concat=n=2:v=0:a=1[out]"
    result = subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", firstfile, "-i", secondfile,
                             "-filter_complex", joinfilter, "-map", "[out]",
                             "-c:a", "libmp3lame", "-b:a", "320k", "-f", "mp3", partial])
    if result.returncode != 0:
        print("Re-encoding failed, keeping the unconverted join: " + joinedfile)
        return
    os.replace(partial, joinedfile)

for filename in os.listdir(directory):
    # Ignore the files we made on earlier runs, or they could be trimmed and joined again
    if filename.endswith(".mp3") and not filename.endswith(("-trimmed.mp3", "_joined.mp3")):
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
        
        # What is the file duration?
        filedur_cmd = 'mp3info -p "%S" ' + filepath + ' > /tmp/duration.txt'
        os.system(filedur_cmd)
        f = open("/tmp/duration.txt", "r")
        filedur = f.read()
        filedur = float(filedur)

        if filedur > 2000:
          continue

        if int(filemins) > 29:
          continue

        # We are left with 30 minute files due to play in the first half of the hour
        # Does a 30 min file for the second half of the hour exist?
        target_file = fileyear + filemnth + filedate + "_" + filehour + "30"
        for testfile in os.listdir(directory):
            if target_file in testfile and testfile.endswith(".mp3"):
                secondfile = directory + testfile
                secondfiledur_cmd = 'mp3info -p "%S" ' + secondfile + ' > /tmp/duration.txt'
                os.system(secondfiledur_cmd)
                f = open("/tmp/duration.txt", "r")
                filedur = f.read()
                filedur = float(filedur)
                if filedur > 2000:
                   continue

                # Need to truncate the first file to 30 mins
                outputfile = filepath.replace(".mp3","-trimmed.mp3")
                os.system("ffmpeg -y -ss 00:00:00 -t 00:30:00 -i " + filepath + " -acodec copy " + outputfile)
                #Now concatenate first file to second
                os.system("echo \"file '" + outputfile + "'\nfile '" + secondfile + "'\" > /home/ubuntu/filelist.txt")
                joinedfile = directory + fileyear + filemnth + filedate + "_" + filehour + "00_joined.mp3"
                os.system("ffmpeg -y -f concat -safe 0 -i /home/ubuntu/filelist.txt -c copy " + joinedfile)
                # That copies the audio as is, so if the sample rates differ, replace it with a 48k re-encode
                # This is slower, so only do it for programmes due soon (a later hourly run will do the others)
                if fileplay < datetime.datetime.now() + datetime.timedelta(hours=2) and get_samplerate(outputfile) != get_samplerate(secondfile):
                    join_as_48k(outputfile, secondfile, joinedfile)