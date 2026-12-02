# Улучшения 7–9: «Выбери поток», плейлисты в библиотеке, состояние prev/next

> Статус: план (архитектура). Реализация — отдельной Code-подзадачей.
> Режим валидации проекта: **никаких вызовов `esphome` CLI**; только
> `python tests/yaml_syntax_check.py`, grep-перекрёстные проверки и ручной
> разбор объединённого конфига. Финальная проверка — на сборочном хосте/устройстве.

## 1. Цель

1. На Now Playing заменить плейсхолдер `Выбери радиостанцию` на `Выбери поток`.
2. Наполнять библиотеку (Stations page) не только любимыми радиостанциями, но и
   любимыми плейлистами Music Assistant. Выбран вариант **единого списка из 16
   слотов**: сначала радиостанции (по имени), затем плейлисты (по имени) —
   плейлисты занимают свободные слоты, лимит остаётся 16.
3. Кнопки `prev`/`next` делать **неактивными** для любой радиостанции (включая
   offline-воспроизведение) и в простое; **активными** — только когда играет
   плейлист или не-радио стрим из Music Assistant.

## 2. Принятые решения

| Вопрос | Решение |
|---|---|
| Размещение плейлистов | Один список на `page_stations`, 16 слотов, радио → плейлисты |
| Лимит | `limit: 16` для радио + `limit: 16` для плейлистов, объединение и обрезка до 16 |
| Источник данных | Один HA trigger-based template sensor `sensor.ma_radio_favorites` (entity_id сохраняется, меняется только семантика/имя) |
| Идентификация плейлиста на устройстве | Префикс URI `library://playlist/` (без новых 16 сенсоров типа) |
| Логотипы плейлистов | Та же статическая схема `logo_<slug>.png` (офлайн, без сетевых загрузок). Если скомпилированного логотипа нет — глиф `${text_equalizer}` (уже в `menu24`) в слоте логотипа |
| prev/next: HA-режим | `enabled = player_playing && !media_content_id.startsWith("library://radio/")` |
| prev/next: offline | всегда `disabled` (играет радиостанция или простой) |
| Заголовок страницы | `Станции` → `Библиотека` (страница теперь содержит и плейлисты) |

## 3. Схема

```mermaid
flowchart LR
    A[MA server] -->|get_library radio favorite true limit 16| B[HA action favorites]
    A -->|get_library playlist favorite true limit 16| C[HA action playlists]
    B --> D[sensor.ma_radio_favorites 16 slots]
    C --> D
    D -->|station_N_name/uri/image| E[ESPHome text sensors]
    E --> F[refresh_stations]
    F --> G[page_stations slots 1..16]
    G -->|on_click current_station| H[play_station]
    H -->|library URI music| I[MA mirror media_player]
    I -->|media_content_id| J[ma_media_content_id sensor]
    J --> K[update_transport_state]
    L[player_playing on_play/on_pause/on_idle] --> K
    K -->|LV_STATE_DISABLED + opa| M[mp_btn_prev / mp_btn_next]
```

## 4. Изменения по файлам

### 4.1 [`packages/esp-web-radio-page_now_playing.yaml`](../packages/esp-web-radio-page_now_playing.yaml:364)

- Плейсхолдер `mp_station_title`: `text: "Выбери радиостанцию"` → `text: "Выбери поток"`.
- Добавить `id` глифам кнопок prev/next (нужны для disabled-стилизации):
  - `mp_btn_prev` → label `id: mp_lbl_prev_icon`;
  - `mp_btn_next` → label `id: mp_lbl_next_icon`.
- В `on_click` обеих кнопок добавить защитный guard первой строкой:
  ```yaml
  - if:
      condition:
        lambda: 'return id(prev_next_enabled);'
      then:
        # существующая логика prev/next без изменений
  ```
  (disabled-состояние LVGL уже блокирует клики; guard — страховка от
  программных вызовов/гонок.)

### 4.2 [`ha_template_sensors.yaml`](../ha_template_sensors.yaml:64) — объединённый сенсор

1. Оставить первый action `music_assistant.get_library` (`media_type: radio`,
   `favorite: true`, `limit: 16`, `order_by: name`, `response_variable: favorites`).
2. Добавить второй action:
   ```yaml
   - action: music_assistant.get_library
     data:
       config_entry_id: "{{ config_entry_id('media_player.esp_radio_ma') }}"
       media_type: playlist
       favorite: true
       limit: 16
       order_by: name
     response_variable: playlists
     continue_on_error: true
   ```
3. Сенсор: `name: "MA Library Favorites"`, **entity_id сохраняется**
   (`unique_id: ma_radio_favorites`, `default_entity_id: sensor.ma_radio_favorites`) —
   это избавляет от правки 48 привязок в ESPHome.
4. `state`/`count` = `min(radios + playlists, 16)`.
5. Атрибуты `station_N_name` / `station_N_uri` берутся из объединённого списка:
   ```jinja
   {{ ((favorites['items'] | default([])) + (playlists['items'] | default([])))[N]['name']
      if (((favorites['items'] | default([])) + (playlists['items'] | default([]))) | count) > N else '' }}
   ```
6. `station_N_image` — для **всех** элементов объединённого списка (радио и
   плейлисты), по тому же ключу `logo_<slug>.png`:
   ```jinja
   {{ ('logo_' ~ ((((favorites['items'] | default([])) + (playlists['items'] | default([])))[N]['name']) | slugify) ~ '.png')
      if ((((favorites['items'] | default([])) + (playlists['items'] | default([]))) | count) > N) else '' }}
   ```
   Пустой/неизвестный image → tinted-плейсхолдер; для плейлиста он заливается
   акцентным цветом (style-only, без новых виджетов — см. 4.4). Статические
   логотипы для плейлистов синхронизируются тем же
   `tools/sync_ma_favorites.py`.
7. Обновить шапку файла: сенсор теперь зеркало «радио + плейлисты», `limit: 16`
   относится к каждому типу, итог обрезается до 16.

### 4.3 [`packages/esp-web-radio-page_stations.yaml`](../packages/esp-web-radio-page_stations.yaml:53)

- Заголовок `st_title`: `text: "Библиотека"`.
- **Новых виджетов не добавлять.** Первая реализация с 16 label `st_note_N`
  вызывала boot-crash `LoadStoreAlignment` (см. §7), поэтому маркер плейлиста
  сделан только стилем уже существующего `st_logo_N`: если скомпилированного
  логотипа нет и URI начинается с `library://playlist/`, слот заливается
  акцентным цветом (`bg_opa: COVER`), иначе возвращается обычная прозрачность
  (`LV_OPA_20`). Логика живёт в 16 обработчиках `station_N_img`
  ([`packages/esp-web-radio-homeassistant.yaml`](../packages/esp-web-radio-homeassistant.yaml)).
- Комментарий в шапке: список = радиостанции, затем плейлисты; плейлист
  определяется по префиксу URI `library://playlist/`.

### 4.4 [`packages/esp-web-radio-lvgl_ui.yaml`](../packages/esp-web-radio-lvgl_ui.yaml:188) — `refresh_stations`

Маркер плейлиста реализован **в 16 обработчиках `station_N_img`**
(`esp-web-radio-homeassistant.yaml`), без изменения `refresh_stations` и без
новых виджетов:
```yaml
then:   # скомпилированный логотип найден
  - lvgl.image.update: { id: st_logo_pic_N, src: { mapping: logo_mapping, value: !lambda 'return x;' } }
  - lvgl.widget.show: st_logo_pic_N
  - lambda: 'lv_obj_set_style_bg_opa(id(st_logo_N), LV_OPA_20, 0);'
else:   # логотипа нет
  - lvgl.widget.hide: st_logo_pic_N
  - if:
      condition:
        lambda: 'return id(station_N_url).has_state() && id(station_N_url).state.rfind("library://playlist/", 0) == 0;'
      then:
        - lambda: 'lv_obj_set_style_bg_opa(id(st_logo_N), LV_OPA_COVER, 0);'
      else:
        - lambda: 'lv_obj_set_style_bg_opa(id(st_logo_N), LV_OPA_20, 0);'
```
- `station_total` уже считается по видимым слотам — менять не нужно.
- В `api.on_client_connected` (после `id(ha_connected) = true;`) и
  `api.on_client_disconnected` (после `id(ha_connected) = false;`) добавить
  `- script.execute: update_transport_state` (после `refresh_stations`).

### 4.5 [`packages/esp-web-radio-homeassistant.yaml`](../packages/esp-web-radio-homeassistant.yaml:757) — состояние транспорта

- Новый global рядом с `player_playing`:
  ```yaml
  - id: prev_next_enabled
    type: bool
    restore_value: no
    initial_value: "false"
  ```
- Новый script:
  ```yaml
  - id: update_transport_state
    then:
      - lambda: |-
          bool is_radio = !id(ha_connected);   // offline = всегда радиостанция
          if (id(ha_connected) && id(ma_media_content_id).has_state()) {
            const std::string &cid = id(ma_media_content_id).state;
            if (cid.rfind("library://radio/", 0) == 0) is_radio = true;
          }
          id(prev_next_enabled) = id(player_playing) && !is_radio;
      - lambda: |-
          lv_obj_t *b1 = id(mp_btn_prev);
          lv_obj_t *b2 = id(mp_btn_next);
          lv_obj_t *l1 = id(mp_lbl_prev_icon);
          lv_obj_t *l2 = id(mp_lbl_next_icon);
          lv_opa_t bg = id(prev_next_enabled) ? LV_OPA_COVER : LV_OPA_40;
          lv_opa_t fg = id(prev_next_enabled) ? LV_OPA_COVER : LV_OPA_40;
          lv_obj_set_style_bg_opa(b1, bg, 0);
          lv_obj_set_style_bg_opa(b2, bg, 0);
          lv_obj_set_style_text_opa(l1, fg, 0);
          lv_obj_set_style_text_opa(l2, fg, 0);
          if (id(prev_next_enabled)) {
            lv_obj_clear_state(b1, LV_STATE_DISABLED);
            lv_obj_clear_state(b2, LV_STATE_DISABLED);
          } else {
            lv_obj_add_state(b1, LV_STATE_DISABLED);
            lv_obj_add_state(b2, LV_STATE_DISABLED);
          }
  ```
  > Почему не `disabled:` в `style_definitions`: глобальная тема задаёт
  > `text_color` каждому label, поэтому цвет глифа не наследуется от кнопки.
  > Управление через `text_opa`/`bg_opa` не требует hex-литералов на странице
  > (правило «no raw hex on pages» соблюдается).
- Вызовы `update_transport_state`:
  - в `ma_media_content_id.on_value` (после `sync_now_playing_title`);
  - в `ma_media_album.on_value` не нужен;
  - в `esp-web-radio-audio.yaml` — в `on_play`, `on_pause`, `on_idle`
    (после изменения `player_playing`);
  - в `esp-web-radio.yaml` `on_boot` — начальное disabled-состояние;
  - в `api.on_client_connected` / `on_client_disconnected` (см. 4.4).

### 4.6 [`packages/esp-web-radio-audio.yaml`](../packages/esp-web-radio-audio.yaml:150)

В `on_play`, `on_pause`, `on_idle` добавить:
```yaml
- script.execute: update_transport_state
```

### 4.7 Документация

- [`README.md`](../README.md:33): Stations page — «Библиотека», радио + плейлисты,
  лимит 16, нота для плейлистов; таблица `mp_btn_prev/next` — правило disabled;
  раздел Music Assistant — второй `get_library` для `media_type: playlist`.
- [`TODO.md`](../TODO.md:58): добавить выполненные пункты после реализации.
- При необходимости — [`tools/sync_ma_favorites.py`](../tools/sync_ma_favorites.py:1):
  проверить, что он не завязан на «только радио» (логотипы плейлистов не
  синхронизируются — это ожидаемо).

## 5. Риски и проверки

| Риск | Митигация |
|---|---|
| `playlists['items']` отсутствует при ошибке action | `default([])` в шаблонах + `continue_on_error: true` |
| Плейлист с именем, совпадающим со станцией, получит чужой логотип | Осознанно: ключ логотипа общий (`logo_<slug>.png`), как и у радио; при необходимости переименовать плейлист/иконку |
| `media_content_id` для радио не начинается с `library://radio/` | fallback: в HA-режиме при пустом/неизвестном id кнопки активны (трактуем как стрим MA); на устройстве проверить лог `MA media_content_id=...` |
| `LV_STATE_DISABLED` не блокирует клик в используемой версии LVGL | дополнительный guard `if (id(prev_next_enabled))` в `on_click` |
| Вызов `update_transport_state` до создания LVGL-виджетов | не вызывать из `setup()`; только `on_boot`/API/триггеры плеера |
| Плейлист из 0 треков / недоступен | MA вернёт ошибку — action с `continue_on_error`, слот просто не появится |

## 6. Чеклист валидации (Code mode)

1. `python tests/yaml_syntax_check.py` — синтаксис всех YAML.
2. grep: `ma_radio_favorites` (привязки не разъехались), `prev_next_enabled`, `update_transport_state`, `library://playlist/`.
3. Ручная проверка объединённого конфига: нет дублей `id`, все 16 обработчиков `station_N_img` применяют style-only маркер, новых виджетов нет.
4. На устройстве: метка «Выбери поток»; плейлисты видны после радиостанций; тап плейлиста играет; prev/next серые во время радио и в простое, активны на плейлисте/стриме MA; offline — всегда серые; навигация по станциям остаётся через страницу «Библиотека».

## 7. Диагностика boot-crash (LoadStoreAlignment)

После первой реализации устройство уходило в boot-loop: паника
`LoadStoreAlignment` в `usb_serial_jtag_write` (мусорный адрес мьютекса
`0x6C6F76AB`) сразу после первого boot-лога, т.е. память повреждалась ещё в
полном `setup()`. Safe mode стартовал, значит прошивка валидна.

Диагностическая сборка (bisect):
- удалены 16 label-виджетов `st_note_N` и вся логика вокруг них
  (`refresh_stations`, обработчики `station_N_img`);
- добавлены boot-маркеры `bootstep:` в `on_boot` (`esp-web-radio.yaml`);
- остальные изменения (плейлисты в библиотеке, `update_transport_state`,
  guard prev/next) сохранены.

Результат: сборка без `st_note_N` стартовала, все `bootstep:` прошли
(`no_crash.txt`). **Причина подтверждена — создание 16 дополнительных
LVGL-виджетов.** Итоговое решение: маркер плейлиста реализован style-only
через существующий `st_logo_N` (`bg_opa`), без новых виджетов; boot-маркеры
удалены. Это же объясняет, почему проблема не зависела от версии ESPHome
(2026.11.1/2026.11.2/2026.12.2) и от чистого билда.
