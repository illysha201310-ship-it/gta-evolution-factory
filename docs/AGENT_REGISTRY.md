# AGENT REGISTRY (сгенерировано из живой базы)

Статус «подключён» = агент реально исполняется (LLM-рантайм или локальный код). «ожидает» = должность определена, но ей пока нечем работать (нет аккаунтов/данных).


## Executive

| ID | Имя | Должность | Исполнение | Модель | Статус | Инструменты | KPI | Инструкции |
|---|---|---|---|---|---|---|---|---|
| `ceo` | Виктор | CEO | llm | deep | подключён | WebSearch | Рост выручки; доля успешных рубрик; качество решений | v1 |
| `coo` | Ольга | COO | llm | balanced | подключён | — | Время цикла; % задач в срок; простои | v1 |
| `cso` | Арсений | Chief Strategy Officer | llm | deep | подключён | WebSearch,WebFetch | Новые направления с подтверждённым спросом; точность прогнозов | v1 |

## Research

| ID | Имя | Должность | Исполнение | Модель | Статус | Инструменты | KPI | Инструкции |
|---|---|---|---|---|---|---|---|---|
| `head-of-research` | Марина | Head of Research | llm | balanced | подключён | WebSearch,WebFetch | Точность фактов (0 опровержений); полезность исследований для сценариев | v1 |
| `lore-researcher` | Глеб | GTA Lore Researcher | llm | balanced | подключён | WebSearch,WebFetch | Проверенные факты/неделю; 0 ложных фактов | v1 |
| `gta6-researcher` | Лиза | GTA 6 Researcher | llm | balanced | подключён | WebSearch,WebFetch | Скорость реакции на новости GTA 6; точность | v1 |
| `competitor-analyst` | Денис | Competitor Analyst | llm | balanced | подключён | WebSearch,WebFetch | Найденные рабочие форматы; точность разборов | v1 |
| `trend-hunter` | Ника | Trend Hunter | llm | fast | подключён | WebSearch,WebFetch | Тренды, давшие ролик с хорошим удержанием | v1 |
| `tool-scout` | Тимур | Tool Scout | llm | fast | подключён | WebSearch,WebFetch | Внедрённые инструменты, давшие экономию времени/качества | v1 |

## Creative

| ID | Имя | Должность | Исполнение | Модель | Статус | Инструменты | KPI | Инструкции |
|---|---|---|---|---|---|---|---|---|
| `creative-director` | Алиса | Creative Director | llm | deep | подключён | — | Средняя оценка одобренных идей vs факт; узнаваемость стиля | v1 |
| `idea-generator` | Макс | Idea Generator | llm | balanced | подключён | — | Доля идей, прошедших отбор; доля идей, ставших хитами | v1 |
| `scriptwriter` | Роман | Scriptwriter | llm | deep | подключён | — | Удержание на 3 сек; досмотры; % сценариев без правок QA | v1 |
| `storyteller` | Вера | Storytelling Specialist | llm | balanced | подключён | — | Рост удержания после правок | v1 |
| `localization-lead` | Ханна | Localization Lead (EN/DE) | llm | balanced | подключён | — | Просмотры локализованных версий; RPM по языкам | v1 |

## Production

| ID | Имя | Должность | Исполнение | Модель | Статус | Инструменты | KPI | Инструкции |
|---|---|---|---|---|---|---|---|---|
| `production-manager` | Игорь | Production Manager | llm | balanced | подключён | — | Время от сценария до рендера; % рендеров без переделок | v1 |
| `asset-librarian` | Архив | Asset Librarian | local | fast | подключён | ffprobe,ffmpeg | Каталогизированные минуты материала | v1 |
| `video-editor` | Монтаж-1 | Video Editor | local | fast | подключён | ffmpeg | Рендеры/день; 0 технических ошибок | v1 |
| `motion-designer` | Моушн | Motion Designer | local | fast | подключён | Pillow | Узнаваемость графики | v1 |
| `sound-designer` | Звук | Sound Designer | local | fast | подключён | edge-tts,ffmpeg | Громкость -14 LUFS; разборчивость голоса | v1 |
| `thumbnail-designer` | Обложка | Thumbnail Designer | local | fast | подключён | Pillow | CTR обложек (когда будут данные) | v1 |

## Distribution

| ID | Имя | Должность | Исполнение | Модель | Статус | Инструменты | KPI | Инструкции |
|---|---|---|---|---|---|---|---|---|
| `youtube-manager` | Юлия | YouTube Manager | llm | balanced | подключён | — | Просмотры Shorts; подписки с Shorts | v1 |
| `tiktok-manager` | Тоня | TikTok Manager | llm | balanced | подключён | — | Просмотры TikTok; досмотры; рост подписчиков | v1 |
| `publishing-manager` | Павел | Publishing Manager | llm | fast | подключён | — | Публикации по плану; 0 ошибок метаданных | v1 |
| `community-manager` | Кира | Community Manager | llm | fast | ожидает | — | Ответы на комментарии; идеи из комментариев | v1 |

## Analytics

| ID | Имя | Должность | Исполнение | Модель | Статус | Инструменты | KPI | Инструкции |
|---|---|---|---|---|---|---|---|---|
| `head-of-analytics` | Антон | Head of Analytics | llm | balanced | подключён | — | Точность выводов; влияние рекомендаций на метрики | v1 |
| `retention-analyst` | Оля Р. | Retention Analyst | llm | balanced | ожидает | — | Найденные точки отвала | v1 |
| `growth-hacker` | Гоша | Growth Hacker | llm | balanced | подключён | WebSearch | Органический рост без накруток | v1 |
| `ab-testing` | А/Б | A/B Testing Agent | llm | fast | подключён | — | Завершённые эксперименты со значимым результатом | v1 |
| `revenue-analyst` | Рита | Revenue Analyst | llm | balanced | подключён | WebSearch | Точность финпрогноза | v1 |
| `partnerships-manager` | Стас | Partnerships & Sponsorship | llm | balanced | подключён | WebSearch | Подписанные партнёрства; доход с партнёрок | v1 |

## Legal & Quality

| ID | Имя | Должность | Исполнение | Модель | Статус | Инструменты | KPI | Инструкции |
|---|---|---|---|---|---|---|---|---|
| `quality-assurance` | Кью | Quality Assurance | llm | balanced | подключён | — | % роликов без возвратов после публикации; найденные ошибки | v1 |
| `qa-tech` | QA-бот | QA Technical Checker | local | fast | подключён | ffprobe | 0 технических брака | v1 |
| `copyright-specialist` | Лев | Copyright Specialist | llm | balanced | подключён | WebSearch,WebFetch | 0 страйков/клеймов | v1 |
| `platform-policy` | Полина | Platform Policy Specialist | llm | balanced | подключён | WebSearch,WebFetch | Рекламная пригодность роликов | v1 |
| `fact-checker` | Факт | Fact Checker | llm | balanced | подключён | WebSearch,WebFetch | 0 опровергнутых фактов в эфире | v1 |

## AI Development

| ID | Имя | Должность | Исполнение | Модель | Статус | Инструменты | KPI | Инструкции |
|---|---|---|---|---|---|---|---|---|
| `ai-training-manager` | Тренер | AI Training Manager | llm | deep | подключён | — | Рост KPI агентов после смены инструкций | v1 |
| `automation-engineer` | Авто | Automation Engineer | llm | balanced | подключён | — | Сэкономленные минуты ручной работы | v1 |
| `technical-architect` | Архитектор | Technical Architect | llm | deep | подключён | — | Аптайм пайплайна; стоимость цикла | v1 |


Полные тексты инструкций: таблица `agent_prompts` (версии, автор, причина) и вкладка AI Employees в дашборде.
