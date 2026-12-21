start-hello = Привет, { $username } <tg-emoji emoji-id="5472055112702629499">👋</tg-emoji>
              {""}

bot-desription = Вы можете скинуть мне ссылку на плейлист, альбом или трек Spotify и получить MP3.

will-delete = Это сообщение удалится через { $delay ->
                [one] { $delay } секунду
                [few] { $delay } секунды
               *[other] { $delay } секунд
              }

stranger = Странник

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

spotify-instructions = Пришлите публичную ссылку Spotify на трек, альбом или плейлист, чтобы получить MP3.

spotify-busy = Сейчас обрабатывается другая ссылка. Отправьте свою чуть позже.

spotify-preparing = Готовлю MP3…

spotify-loading-collection = Загружаю список треков…

spotify-collection-queued = { $title } · { $count ->
                              [one] { $count } трек
                              [few] { $count } трека
                             *[other] { $count } треков
                            }. Добавлено в очередь, начинаю скачивание…

spotify-picker-summary = Треков: { $total } · Выбрано: { $selected }

spotify-picker-search-active = Поиск: «{ $query }» (найдено: { $found })

spotify-picker-no-matches = По запросу ничего не найдено.

spotify-picker-hint = Нажмите на нужные треки, затем «Скачать».

spotify-picker-download-selected = Скачать ({ $count })

spotify-picker-download-all = Скачать все ({ $count })

spotify-picker-select-all = Выбрать все

spotify-picker-clear = Снять выбор

spotify-picker-search-btn = Поиск

spotify-picker-search-reset = Сбросить поиск

spotify-picker-search-prompt = Отправьте название трека или исполнителя для поиска:

spotify-picker-back = ← Назад

spotify-picker-cancel = Отмена

spotify-metadata-failed = Не удалось получить метаданные Spotify. Попробуйте позже.

spotify-playlist-fallback = Плейлист Spotify

spotify-album-fallback = Альбом Spotify

spotify-collection-start = { $title } · { $count ->
                             [one] { $count } трек
                             [few] { $count } трека
                            *[other] { $count } треков
                           }. Скачиваю…

spotify-collection-done = Готово: { $downloaded } из { $total } треков.

spotify-missing-header = Пропущенные треки

spotify-untitled-track = Без названия

spotify-download-failed = Не удалось загрузить MP3.

spotify-upload-failed = Telegram не принял файл.

spotify-error-video-not-found = SpotSaver не нашёл аудиоисточник для этого трека.

spotify-error-download-link-missing = SpotSaver не смог подготовить MP3 для этого трека.

spotify-error-private-playlist = Список треков этого плейлиста недоступен без входа. Пришлите ссылку на публичный плейлист Spotify.

spotify-error-no-tracks-found = Сервис метаданных не нашёл треки по ссылке Spotify.

spotify-error-not-single-track = Сервис метаданных не вернул один трек.

spotify-error-invalid-item-format = Сервис метаданных вернул неизвестный формат трека.

spotify-error-missing-track-metadata = У трека нет названия или исполнителя.

spotify-error-invalid-duration = Не удалось определить длительность трека.

spotify-error-invalid-content-type = Сервис вернул страницу вместо MP3.

spotify-error-file-too-large = MP3 превышает лимит загрузки бота в 50 МБ.

spotify-error-invalid-mp3-header = Сервис вернул файл без заголовка MP3.

spotify-error-empty-audio = Сервис вернул пустой или неполный файл.