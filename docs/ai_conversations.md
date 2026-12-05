# שיחות עם כלי AI

כל העבודה נעשתה ב-Claude Code (אפליקציית Claude Desktop, לשונית Code), בתאריך 03.12.2026.
הייצוא: בכל שיחה, תפריט השיחה → **Export**. הקובץ (zip) נשמר בתיקיית Downloads, ומעבירים אותו ל-`docs/ai_conversations/`.

> לפני שמכניסים ייצוא ל-repo: לבדוק שאין בו מפתחות API או פרטים אישיים.

> **מצב ייצוא (03.12.2026):** שיחות 1–6 יוצאו אוטומטית (כלי `export_transcript`) לתיקיית Downloads. הכלי מוגבל ל-6 ייצואים בשעה, ולכן 7–15 עוד לא יוצאו. העתקת הקבצים ל-repo לא בוצעה: היא דורשת אישור, ובקבצים יש פרטים אישיים (נתיבים, מייל) שצריך לבדוק קודם.

| # | שיחה | מה נעשה | יוצא? |
|---|---|---|---|
| 1 | בדיקת לוגיקה חישוב עיקולי שכר | בדיקת הנוסחה מול הנוהל | ☑ `session-export-1796322043789.zip` |
| 2 | FDE home task folder structure | מבנה התיקיות | ☑ `session-export-1796322045655.zip` |
| 3 | FDE home task implementation approaches | גישות למימוש | ☑ `session-export-1796322047008.zip` |
| 4 | PRD.md comment review | סקירת PRD | ☑ `session-export-1796322048300.zip` |
| 5 | תשלום מזונות ותדירות תשלום | שאלת מזונות / עובד יומי | ☑ `session-export-1796322049768.zip` |
| 6 | עדכוני flowchart.html | תרשים הזרימה | ☑ `session-export-1796322051499.zip` |
| 7 | PRD Phase 0 & 1 implementation | Phases 0–1 | ☐ |
| 8 | Document location reference | מיקום המסמכים | ☐ |
| 9 | Phase 2 & 3 progress tracking | Phases 2–3 | ☐ |
| 10 | Phase 4 start | Phase 4 | ☐ |
| 11 | עמוד תיאור בעיה ומדידה | עמוד בעיה ומדדים ב-flowchart | ☐ |
| 12 | הסברים של WORKFLOW | הסברי קבצים בתרשים | ☐ |
| 13 | Phase 5 & 6 completion | Phases 5–6 | ☐ |
| 14 | Phase 7 progress tracking | הגשה: README, output, מצגת, שאלות | ☐ |
| 15 | PRD phase-comments review | מעבר על הערות כל ה-Phases ותיקון פתוחים | ☐ |

**הפרומפטים לחילוץ** (הפרומפט שהמערכת עצמה שולחת ל-Claude) נמצאים בקוד: `src/extract.py`.
