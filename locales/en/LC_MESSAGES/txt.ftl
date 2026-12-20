start-hello = Hello, { $username } 👋!
              {""}

bot-desription = You can send me a link to a Spotify playlist, album, or track and receive an MP3.

will-delete = This message will be deleted after { $delay ->
                [one] { $delay } second
               *[other] { $delay } seconds
              }

stranger = Stranger

help-command = This is a bot template created by <b>Mikhail Kryzhanovsky</b>. He is the author of courses on telegram bots on Stepik.

               The following commands are available as a mini-demonstration of the capabilities:

               <b>Delayed deletion of messages:</b>

               /del - Send a message that will be deleted automatically in a few seconds

               <b>Background and scheduled tasks:</b>
               
               /simple - Create a simple task that will start running immediately
               /delay - Create a task that will start running in 5 seconds
               /periodic - Create a dynamically scheduled periodic task that will run every 2 minutes
               /del_periodic - Delete all periodic tasks

               <b>Common commands:</b>

               /lang - Select the interface language 
               /start - Restart the bot
               /help - View this help

simple-task = Simple task

task-soon = The task will be completed soon!

periodic-task = This is a dynamically scheduled periodic task

no-periodic-tasks = Периодические задачи отсутствуют в расписании

periodic-tasks-deleted = Периодические задачи успешно удалены!

about-author = About author

about-author-link = https://t.me/toBeAnMLspecialist/935

free-course = 🤖 Free course on bots

free-course-link = https://stepik.org/course/120924

advanced-course = 🚀 Advanced course on bots

advanced-course-link = https://stepik.org/a/153850

mlpodcast = Machine Learning Podcast

mlpodcast-link = https://mlpodcast.mave.digital/

back-button = ◀️ Back

save-button = ✅ Save

set-lang-menu = <b>Please select the language of the bot interface</b>

                The 🇬🇧 <b>English</b> language is selected

ru-lang = 🇷🇺 Russian

en-lang = 🇬🇧 English

fr-lang = 🇫🇷 Franch

de-lang = 🇩🇪 German

lang-saved = ✅ The language settings have been saved successfully!

start-command-description = Restart the bot

lang-command-description = Configure the interface language

help-command-description = View the help for the bot

spotify-instructions = Send a public Spotify link to a track, album, or playlist to get an MP3.

spotify-busy = Another link is currently being processed. Please try again in a moment.

spotify-preparing = Preparing MP3…

spotify-metadata-failed = Failed to fetch Spotify metadata. Please try again later.

spotify-playlist-fallback = Spotify Playlist

spotify-album-fallback = Spotify Album

spotify-collection-start = { $title } · { $count ->
                             [one] { $count } track
                            *[other] { $count } tracks
                           }. Checking catalog…

spotify-collection-done = Done: { $downloaded } of { $total } tracks.

spotify-missing-header = Skipped tracks

spotify-untitled-track = Untitled

spotify-download-failed = Failed to download MP3.

spotify-upload-failed = Telegram rejected the audio file.

spotify-error-no-catalog-match = No unambiguous match for this title and artists was found in the catalog.

spotify-error-no-track-page = The catalog did not return a track page.

spotify-error-duration-mismatch = Track duration in the catalog did not match Spotify metadata.

spotify-error-no-mp3-link = The catalog did not provide an MP3 download link.

spotify-error-private-playlist = This playlist cannot be accessed without logging in. Please send a link to a public Spotify playlist.

spotify-error-no-tracks-found = The metadata service found no tracks for this Spotify link.

spotify-error-not-single-track = The metadata service did not return a single track.

spotify-error-invalid-item-format = The metadata service returned an unknown track format.

spotify-error-missing-track-metadata = The track is missing a title or artist.

spotify-error-invalid-duration = Could not determine the track duration.

spotify-error-invalid-content-type = The catalog link returned a webpage instead of an MP3.

spotify-error-file-too-large = The MP3 exceeds the 50 MB bot upload limit.

spotify-error-invalid-mp3-header = The catalog link returned a file without a valid MP3 header.

spotify-error-empty-audio = The catalog link returned an empty or incomplete file.