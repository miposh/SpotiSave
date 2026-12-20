start-hello = Привет, { $username } 👋!
              {""}

bot-desription = Вы можете скинуть мне ссылку на плейлист, альбом или трек Spotify и получить MP3.

will-delete = Это сообщение удалится через { $delay ->
                [one] { $delay } секунду
                [few] { $delay } секунды
               *[other] { $delay } секунд
              }

stranger = Странник

help-command = Это шаблон бота, написанный <b>Михаилом Крыжановским</b>. Автором курсов по телеграм-ботам на Степике.

               В качестве мини-демонстрации возможностей доступны следующие команды:

               <b>Отложенное удаление сообщений:</b>

               /del - Отправить сообщение, которое будет удалено автоматически через несколько секунд

               <b>Фоновые и планируемые по времени задачи:</b>
               
               /simple - Создать простую задачу, которая начнёт выполняться сразу
               /delay - Создать задачу, которая начнёт выполняться через 5 секунд
               /periodic - Создать динамически планируемую периодическую задачу, которая будет выполняться раз в 2 минуты
               /del_periodic - Удалить все периодические задачи

               <b>Общие команды:</b>

               /lang - Выбрать язык интерфейса
               /start - Перезапустить бота
               /help - Посмотреть эту справку

simple-task = Простая задача

task-soon = Задача выполнится скоро!

periodic-task = Это динамически планируемая периодическая задача

no-periodic-tasks = Периодические задачи отсутствуют в расписании

periodic-tasks-deleted = Периодические задачи успешно удалены!

about-author = Об авторе

about-author-link = https://t.me/toBeAnMLspecialist/935

free-course = 🤖 Бесплатный курс по ботам

free-course-link = https://stepik.org/course/120924

advanced-course = 🚀 Продвинутый курс по ботам

advanced-course-link = https://stepik.org/a/153850

mlpodcast = Machine Learning Podcast

mlpodcast-link = https://mlpodcast.mave.digital/

back-button = ◀️ Назад

save-button = ✅ Сохранить

set-lang-menu = <b>Пожалуйста, выберите язык интерфейса бота</b>

                Выбран 🇷🇺 <b>Русский язык</b>

ru-lang = 🇷🇺 Русский

en-lang = 🇬🇧 Английский

fr-lang = 🇫🇷 Французский

de-lang = 🇩🇪 Немецкий

lang-saved = ✅ Настройки языка успешно сохранены!

start-command-description = Перезапустить бота

lang-command-description = Настроить язык интерфейса

help-command-description = Посмотреть справку по работе бота

spotify-instructions = Пришлите публичную ссылку Spotify на трек, альбом или плейлист, чтобы получить MP3.

spotify-busy = Сейчас обрабатывается другая ссылка. Отправьте свою чуть позже.

spotify-preparing = Готовлю MP3…

spotify-metadata-failed = Не удалось получить метаданные Spotify. Попробуйте позже.

spotify-playlist-fallback = Плейлист Spotify

spotify-album-fallback = Альбом Spotify

spotify-collection-start = { $title } · { $count ->
                             [one] { $count } трек
                             [few] { $count } трека
                            *[other] { $count } треков
                           }. Проверяю каталог…

spotify-collection-done = Готово: { $downloaded } из { $total } треков.

spotify-missing-header = Пропущенные треки

spotify-untitled-track = Без названия

spotify-download-failed = Не удалось загрузить MP3.

spotify-upload-failed = Telegram не принял файл.

spotify-error-no-catalog-match = В каталоге нет однозначного совпадения по названию и исполнителям.

spotify-error-no-track-page = Каталог не вернул страницу трека.

spotify-error-duration-mismatch = Длительность файла в каталоге не совпала с метаданными Spotify.

spotify-error-no-mp3-link = Каталог не опубликовал ссылку для скачивания MP3.

spotify-error-private-playlist = Список треков этого плейлиста недоступен без входа. Пришлите ссылку на публичный плейлист Spotify.

spotify-error-no-tracks-found = Сервис метаданных не нашёл треки по ссылке Spotify.

spotify-error-not-single-track = Сервис метаданных не вернул один трек.

spotify-error-invalid-item-format = Сервис метаданных вернул неизвестный формат трека.

spotify-error-missing-track-metadata = У трека нет названия или исполнителя.

spotify-error-invalid-duration = Не удалось определить длительность трека.

spotify-error-invalid-content-type = Ссылка каталога вернула страницу вместо MP3.

spotify-error-file-too-large = MP3 превышает лимит загрузки бота в 50 МБ.

spotify-error-invalid-mp3-header = Ссылка каталога вернула файл без заголовка MP3.

spotify-error-empty-audio = Ссылка каталога вернула пустой или неполный файл.