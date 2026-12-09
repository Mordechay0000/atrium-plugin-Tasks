# atrium-plugin-tasks — מטלות

הרחבה ל-Atrium: רשימות של דברים לעשות, משותפות לבית או פרטיות. עד גרסה זו המטלות היו חלק מליבת הבית; עכשיו הן הרחבה, בנויה על אותה פלטפורמה שכל הרחבה מקבלת.

## מה יש

| | |
|---|---|
| רשימות | משותפות לבית, או פרטיות למי שיצר אותן |
| מטלה | כותרת, הערה, מועד ושעה, חזרה (יום, שבוע, חודש, שנה), כוכב |
| תיבת הוספה | קוראת ״מחר 18:30״, ״בעוד 3 ימים״, ״בשבוע הבא״ ושמה את המועד לבד |
| מסך | ״מטלות״ בתפריט: באיחור, היום, בהמשך, בלי תאריך, מה שבוצע |
| כרטיסים | ״רשימת מטלות״ (רשימה אחת) ו״מטלות להיום״ (מכל הרשימות) |
| חיפוש | מטלות פתוחות ורשימות מופיעות בחיפוש של הבית, רק למי שרשאי לראות אותן |
| אוטומציות | טריגרים: הגיעה למועד, נוספה, סומנה כבוצעה (אפשר לצמצם לרשימה או לאדם). פעולות: להוסיף מטלה, לסמן כבוצעה |
| עוזר | "מה יש לי היום?", "תוסיף לקנות חלב מחר", "סמן שסיימתי": מה פתוח, הוספה במשפט וסימון, תמיד בשם מי ששואל |

## איפה הנתונים

בתוך מסד הנתונים של הבית (`ctx.store`): נכנסים לגיבוי, נשמרים בעדכון ובהתקנה מחדש, ונמחקים רק כשמסירים את ההרחבה ״עם הנתונים״. בית שהיו בו מטלות לפני המעבר מקבל אותן כאן אוטומטית, עם אותם מזהים, והאוטומציות שלו מומרות לטריגרים ולפעולות של ההרחבה.

## התקנה

ב-Atrium: **הגדרות ← אינטגרציות ← התקנה ממאגר**, עם הכתובת של המאגר הזה. או:

```bash
python build.py      # dist/tasks-<version>.zip
```

## פיתוח

```bash
python -m pytest tests
python ../atrium-backend/server/atrium/integrations/sdk/atrium_testkit.py .
```

הבדיקות מוצאות את ה-SDK ואת ערכת הבדיקות דרך `ATRIUM_SDK` או דרך תיקיית `atrium-backend` שכנה. אין תלויות מחוץ לספרייה הסטנדרטית של Python.

---

# English

Tasks for Atrium: shared or private lists, due dates and times, repeats, a screen, two cards, the house's search, and triggers and actions for automations. Data lives in the house's database through `ctx.store`. Requires an Atrium with integration storage, screens and `audience` (Atrium API 2; the assistant tools need the house version that hands integration actions to the assistant).
