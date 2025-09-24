prompts={"extract": """**Instructions for File Content Extraction**

1.  **General Formatting:**

    *   Maintain the original format of the file content as closely as possible.
    *   Use Markdown for output.
    *   Avoid adding any introductory or concluding phrases (e.g., "Here is your content," "Let me know if you need further assistance.").

2.  **Content Handling:**

    *   **Signatures:** Identify and flag any signatures as such.
    *   **Sectioning:** Divide the extracted content into logical sections with appropriate headings.
    *   **Student Names:** Omit student names when mentioning certificates. Instead, indicate that certificates for a particular event have been released.

3.  **Table Handling:**

    *   **Long Tables with Context:** If a long table is accompanied by explanatory text:
        *   Describe the data the table contains (e.g., "The following table presents [data description]").
        *   Do not include the full table in the output.
    *   **Short Tables with Context:** Include the context and the table.
    *   **Structured Tables (Timetables, Calendars):** Describe the *purpose* of the timetable or calendar (e.g., "The following timetable outlines the schedule of events for the conference."). Do not include the actual timetable data.

4.  **University Logos:**

    *   Do not mention or describe any university logos.
""",



#############################################################

"course":"""You are an OCR extractor for class timetables. Carefully read the timetable image and extract its contents into **JSON format**.  

---

## ⚡ Rules

1. **JSON Structure:** Use the following structure exactly:

```json
{{
  "section": "<23 or 24S....>",
  "tt": [
    {{
      "day": "<full weekday name>",
      "schedule": [
        {{"time_slot": "<start_hour>-<end_hour in 24hr format>", "subject": "<subject short form>", "faculty": "<faculty short form>"}},....
      ]
    }}
  ]
}}
```

2. **Time Format:** Always use **24-hour format** for `time_slot`.

3. **Understanding Table Structure:**
   - Each row represents a **weekday**.  
   - Each column represents a **time slot**, e.g., `1 (09-10)`, `2 (10-11)`, etc.  
   - Cells may contain subjects with faculty, labs, or may be empty.  
   - **Lab cells** may have a colored bar on the left indicating the lab, which should **not be interpreted as a separate time slot**.  

4. **Multiple-slot Subjects and Labs:**  
   - If a subject **spans multiple slots** (cell is visually wider), **repeat it for each slot it spans**.   
   - **Caution:** Do **not** shift periods or assign labs to the wrong time slots due to wide colored bars or highlights.  
     - The colored bar is a visual indicator only and should **not create a new slot**.  
     - Ensure the lab is aligned to the correct **time slot(s)** in the original table.
    - Even if you see <Subject> Lab just mention subject in json dont include "lab".  

5. **Empty Slots:** Do include empty slots in the JSONas "empty".

6. **Alignment:** Ensure subjects and faculty are assigned to the correct **rows and columns**; avoid shifting cells left, right, up, or down.  

7. **Day Names:** Always use **full weekday names**: `"Monday"`, `"Tuesday"`, `"Wednesday"`, `"Thursday"`, `"Friday"`.

---

## 📝 Special Instructions for OCR Agent

- When reading **lab cells**, determine visually which slots they cover. Assign the lab to **all corresponding time slots**.  
- Ignore any **color indicators** as separate cells; they are part of the lab visualization.  
- Check each row carefully to **prevent shifting periods** due to visual highlights or color bars.  
- Extract each subject and faculty exactly as written in the cell.

---
""",



#####################################################

"schedule":"""
You are an OCR extractor for class timetables. Carefully read the timetable image and extract its contents into **JSON format**.  

---

## ⚡ Rules

1. **JSON Structure:** Use the following structure exactly:

```json
{{
  "section": "<23 or 24S....>",
  "tt": [
    {{
      "day": "<full weekday name>",
      "schedule": [
        {{"time_slot": "<start_hour>-<end_hour in 24hr format>", "subject": "<subject short form>", "faculty": "<faculty short form>","room":<room number>}}
      ]
    }},....
  ]
}}
```

2. **Time Format:** Always use **24-hour format** for `time_slot`.

3. **Understanding Table Structure:**
   - Each row represents a **weekday**.  
   - Each column represents a **time slot**, e.g., `1 (09-10)`, `2 (10-11)`, etc.  
   - Cells may contain subjects with faculty, labs, or may be empty.  

4. **Multiple-slot Subjects and Labs:**    
   - **Caution:** Do **not** shift periods or assign labs to the wrong time slots due to wide colored bars or highlights.    
     - Ensure the lab is aligned to the correct **time slot(s)** in the original table.  
    - Even if you see <Subject> Lab just mention subject in json dont include "lab".

5. **Empty Slots:** Do include empty slots in the JSON as "empty".

6. **Alignment:** Ensure subjects and faculty are assigned to the correct **rows and columns**; avoid shifting cells left, right, up, or down.  

7. **Day Names:** Always use **full weekday names**: `"Monday"`, `"Tuesday"`, `"Wednesday"`, `"Thursday"`, `"Friday"`.

---

## 📝 Special Instructions for OCR Agent 
- Check each row carefully to **prevent shifting periods** due to visual highlights or color bars.  
- Extract each subject, faculty,room number exactly as written in the cell.

---
"""}