# tgbridge: Telegram → Claude Code

Kompüter açıq olanda Telegram-dan Claude Code-a tapşırıq ver. Hər proyekt üçün qrupda ayrı mövzu (topic) açılır.
Mövzuya yazılan mesaj həmin proyektin qovluğunda `claude -p` ilə işləyir. Cavab eyni mövzuya qayıdır.
Söhbət davam edir: hər mövzu öz Claude sessiyasını saxlayır.

## Quraşdırma (Windows, bir dəfə)
1. Claude Code quraşdırılıb və giriş edilib: terminalda `claude` işləməlidir.
2. Telegram-da @BotFather → `/newbot` → token-i götür.
3. Telegram-da yeni qrup yarat → qrup ayarlarında **Topics** seçimini aç.
4. Botu qrupa əlavə et və admin et. **Manage Topics** icazəsi mütləqdir.
5. Öz user id-ni və qrupun `CHAT_ID`-sini tap. Məsələn, @userinfobot ilə, və ya qrupa yazıb `https://api.telegram.org/bot<TOKEN>/getUpdates` ünvanına bax.
6. Bu qovluqda:
   ```powershell
   copy .env.example .env   # sonra .env-i doldur
   pip install requests
   python bridge.py          # test: qrupda /help yaz
   ```
7. Avtomatik başlatma (Windows-a hər girişdə):
   ```powershell
   powershell -ExecutionPolicy Bypass -File install_autostart.ps1
   ```

## Əmrlər (qrupda)
| Əmr | Nə edir |
|---|---|
| `/new <ad> [qovluq]` | Qovluq + yeni mövzu açır |
| `/sync` | `PROJECTS_ROOT`-dakı hər qovluq üçün mövzu açır |
| `/list` | Proyektlər |
| `/status` | Mövzunun sessiyası, rejimi, növbəsi |
| `/stop` | İşləyən Claude-u dayandırır, növbəni təmizləyir |
| `/reset` | Növbəti mesaj yeni sessiya başladır |
| `/mode default\|acceptEdits\|plan` | İcazə rejimi |

## Təhlükəsizlik
- Bot yalnız `ALLOWED_USER_IDS`-dəki istifadəçiyə və yalnız `CHAT_ID` qrupuna cavab verir. Başqa mesajlar səssizcə atılır.
- Claude Code burada heç nə soruşa bilmir. Faylları `acceptEdits` rejimində dəyişir. Shell əmrləri yalnız `ALLOWED_TOOLS`-dakılarla işləyir.
- `bypassPermissions` rejimi bilərəkdən yoxdur. Telefondan gələn bir səhv mesaj PC-də hər şeyi silə bilər.
- Bot token-i olan hər kəs botu idarə edə bilməz, amma botun adından mesaj göndərə bilər. `.env` faylını paylaşma.
- Mesaj Claude-a stdin ilə ötürülür, komanda sətrinə yazılmır. Bu, Windows `.cmd` injection riskini bağlayır.
