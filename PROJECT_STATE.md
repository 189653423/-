# iDroid — состояние этапа 6 (13 декабря 2026)

Рабочая ветка: stability-internet. Этап 5 отложен по согласованию с владельцем (загрузка 11 ГБ); этап 7 не начинать, APK не собирать. Сохранять CPU/RAM/GPU/UI/Camera overlays и существующие строгие критерии CI.

## Проверенная исходная точка
- Основной код до изменений: 299d780d7d746d17a1bb2b09460d51ec1e12374. Регрессия 49082039485, реальная iOS сеть 49082039482, графика 49082039492 — success.
- NECP эксперимент: 49083214360 и 49083657966 success; жизненный цикл клиентов/потоков, привязка сокета, выбор маршрута и уведомления. Это НЕ полный NECP (Skywalk/Nexus, агенты и наблюдатели не подтверждены).
- QUIC эксперимент d499feb4c31c380bd3f41352f2462f7b76cd0a75: 49086969803 failure. H2 ALPN h2, status=0, trusted=0, error -999. H3 negotiated=none, -1004, errno61, add_flow NECP ENOTSUP; host controls H2/H3 passed, guest-check не достиг сервера.
- Media эксперимент 1426a4e8028770cb69e7f5967e7253fd52f73505: 49087205347 failure. JSCore done; MP4 No video track; raw H264 standalone SIGSEGV fault=0x10; при полном boot raw Bad fixture file, decode No video track, installer receipt moving, home-ready=0, WKWebView не достиг сервера. moving начинается до MCM и LS; точный блокирующий вызов пока неизвестен.

## Новое изменение
- Основная ветка: 5223c7884b03015613028ef4451023db979046e0; QUIC: 037d5e849192f3b3eb5bdfdb92684533c692e1da. Реальный Darwin SO_NREAD через FIONREAD с проверкой guest-буфера и EINTR, корректный IP_OUT_IF для loopback; новые host/guest регрессионные тесты. QUIC workflow запускается также при изменении internet-lab.
- Новые runs, на момент записи не завершены: 49091444785 graphics, 49091444770 guest network, 49091444766 regression; 49091448643 QUIC, 49091448578 regression, 49091448594 guest network.
- Следующая точка: устранить нестабильное размещение медиафикстур при boot, диагностировать точный этап MCM/LS и VT/AVAsset, отдельно проверить TLS в окружении настоящих системных служб. Не отключать проверку сертификата или обязательный H3. Ветви экспериментов не сливать до проверки.

## На Vivo X100 Ultra
Фактические Safari, внешние сайты, Wi-Fi/мобильная сеть, реальное GPU/видео, аудио, производительность/нагрев/энергопотребление — не подтверждены. Этап 6 открыт.

## Обновление после параллельного запуска проверок
- Media candidate 3245097fe0e22c2895ef6321b705156e611f2271: стабильное размещение MP4/IDH в /usr/local/share/idroid-media после prepare-data, проверка cmp, явная диагностика загрузки AVAsset tracks и VT, трассировка реальных вызовов MCM и LS установщика. Run 49091686462: kernel и guest-binaries success, execute in_progress.
- Отдельная ветка stability-internet-quic-services, 4d4a73de8aa358b117ba0d7a50db145a0ecb074e: тест обоих протоколов под настоящим launchd, диагностика SecTrust, проверка CA и имени сохранена. Run 49091731382: обе сборки success, execute in_progress.
- Регрессии 49091444766 и 49091448578: все 5 задач в каждом run success. 49091444785 graphics, 49091444770 guest network, 49091448643 HTTP2/3, 49091448594 NECP guest network: in_progress. Облачные результаты новых acceptance tests ещё не получены.
- Следующее действие: прочитать итоговые логи перечисленных run; проверить реальный запрос ADD_FLOW (flags, stats count, agent UUID), реализовать допустимые BSD-потоки без выдуманного Nexus, при необходимости реальные статистику и Skywalk; не считать TLS/QUIC и WebKit закрытыми. Попытка подготовки дополнительного NECP изменения была прервана вопросом пользователя, коммит не подтверждён.
