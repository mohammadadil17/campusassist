# Verbatim LLM prompts used by scripts/generate_students.py

Model: `qwen2.5:7b-instruct` via Ollama `/api/chat`, temperature 0.4, `format` = JSON schema of `LLMBatch` (below), max 3 attempts per batch. Mode of last run: **llm**.

## System prompt

```
You generate realistic but entirely FICTIONAL synthetic student records for a fictional Indian engineering college (Northbridge Institute of Technology). Never use real people's names; invent plausible Indian-style names. Output only JSON that matches the provided schema.
```

## User prompt template

```
Generate exactly {n} synthetic students with these student IDs: {ids}.
Programme assignment (use exactly): {assign}.
Rules:
- batch_year is 2023 or 2024 (mix them).
- cgpa between 5.0 and 9.8 with two decimals; most students between 6.5 and 8.8.
- "records" must contain exactly one entry for EACH course of the student's programme:
  B.Tech CSE courses: CS201 Data Structures, CS202 Database Systems, MA201 Mathematics III, HS201 Professional Communication.
  B.Tech ECE courses: EC201 Signals and Systems, EC202 Digital Electronics, MA202 Probability and Statistics.
- classes_held between 40 and 60; classes_attended <= classes_held; most students attend 75-98% of classes.
- internal_marks 0-40, external_marks 0-60 (total out of 100).
- result is PASS if internal_marks + external_marks >= 40, otherwise FAIL. Rarely (at most 1 in this batch) use ABSENT (external_marks null) or DETAINED (attendance below 75%, both marks null).
- Vary the data realistically: some strong students, some average, a few weak ones.
- Every record of a PASS or FAIL result MUST include integer internal_marks and external_marks.
- Every full_name must be unique and different from these already-used names: {avoid}.

```

## JSON schema passed as `format`

```json
{
  "$defs": {
    "LLMCourseRecord": {
      "properties": {
        "course_code": {
          "title": "Course Code",
          "type": "string"
        },
        "classes_held": {
          "exclusiveMinimum": 0,
          "maximum": 100,
          "title": "Classes Held",
          "type": "integer"
        },
        "classes_attended": {
          "maximum": 100,
          "minimum": 0,
          "title": "Classes Attended",
          "type": "integer"
        },
        "internal_marks": {
          "anyOf": [
            {
              "maximum": 40,
              "minimum": 0,
              "type": "integer"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Internal Marks"
        },
        "external_marks": {
          "anyOf": [
            {
              "maximum": 60,
              "minimum": 0,
              "type": "integer"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "External Marks"
        },
        "result": {
          "enum": [
            "PASS",
            "FAIL",
            "ABSENT",
            "DETAINED"
          ],
          "title": "Result",
          "type": "string"
        }
      },
      "required": [
        "course_code",
        "classes_held",
        "classes_attended",
        "result"
      ],
      "title": "LLMCourseRecord",
      "type": "object"
    },
    "LLMStudent": {
      "properties": {
        "student_id": {
          "pattern": "^S\\d{4}$",
          "title": "Student Id",
          "type": "string"
        },
        "full_name": {
          "minLength": 3,
          "title": "Full Name",
          "type": "string"
        },
        "programme": {
          "enum": [
            "B.Tech CSE",
            "B.Tech ECE"
          ],
          "title": "Programme",
          "type": "string"
        },
        "batch_year": {
          "enum": [
            2023,
            2024
          ],
          "title": "Batch Year",
          "type": "integer"
        },
        "cgpa": {
          "maximum": 10,
          "minimum": 0,
          "title": "Cgpa",
          "type": "number"
        },
        "records": {
          "items": {
            "$ref": "#/$defs/LLMCourseRecord"
          },
          "title": "Records",
          "type": "array"
        }
      },
      "required": [
        "student_id",
        "full_name",
        "programme",
        "batch_year",
        "cgpa",
        "records"
      ],
      "title": "LLMStudent",
      "type": "object"
    }
  },
  "properties": {
    "students": {
      "items": {
        "$ref": "#/$defs/LLMStudent"
      },
      "title": "Students",
      "type": "array"
    }
  },
  "required": [
    "students"
  ],
  "title": "LLMBatch",
  "type": "object"
}
```

## User prompt sent, batch 1

```
Generate exactly 5 synthetic students with these student IDs: S1001, S1002, S1003, S1004, S1005.
Programme assignment (use exactly): S1001=B.Tech CSE, S1002=B.Tech ECE, S1003=B.Tech CSE, S1004=B.Tech ECE, S1005=B.Tech CSE.
Rules:
- batch_year is 2023 or 2024 (mix them).
- cgpa between 5.0 and 9.8 with two decimals; most students between 6.5 and 8.8.
- "records" must contain exactly one entry for EACH course of the student's programme:
  B.Tech CSE courses: CS201 Data Structures, CS202 Database Systems, MA201 Mathematics III, HS201 Professional Communication.
  B.Tech ECE courses: EC201 Signals and Systems, EC202 Digital Electronics, MA202 Probability and Statistics.
- classes_held between 40 and 60; classes_attended <= classes_held; most students attend 75-98% of classes.
- internal_marks 0-40, external_marks 0-60 (total out of 100).
- result is PASS if internal_marks + external_marks >= 40, otherwise FAIL. Rarely (at most 1 in this batch) use ABSENT (external_marks null) or DETAINED (attendance below 75%, both marks null).
- Vary the data realistically: some strong students, some average, a few weak ones.
- Every record of a PASS or FAIL result MUST include integer internal_marks and external_marks.
- Every full_name must be unique and different from these already-used names: (none yet).

```

## User prompt sent, batch 2

```
Generate exactly 5 synthetic students with these student IDs: S1006, S1007, S1008, S1009, S1010.
Programme assignment (use exactly): S1006=B.Tech ECE, S1007=B.Tech CSE, S1008=B.Tech ECE, S1009=B.Tech CSE, S1010=B.Tech ECE.
Rules:
- batch_year is 2023 or 2024 (mix them).
- cgpa between 5.0 and 9.8 with two decimals; most students between 6.5 and 8.8.
- "records" must contain exactly one entry for EACH course of the student's programme:
  B.Tech CSE courses: CS201 Data Structures, CS202 Database Systems, MA201 Mathematics III, HS201 Professional Communication.
  B.Tech ECE courses: EC201 Signals and Systems, EC202 Digital Electronics, MA202 Probability and Statistics.
- classes_held between 40 and 60; classes_attended <= classes_held; most students attend 75-98% of classes.
- internal_marks 0-40, external_marks 0-60 (total out of 100).
- result is PASS if internal_marks + external_marks >= 40, otherwise FAIL. Rarely (at most 1 in this batch) use ABSENT (external_marks null) or DETAINED (attendance below 75%, both marks null).
- Vary the data realistically: some strong students, some average, a few weak ones.
- Every record of a PASS or FAIL result MUST include integer internal_marks and external_marks.
- Every full_name must be unique and different from these already-used names: Ankita Srivastava, Neha Choudhary, Priya Gupta, Rahul Sharma, Sandeep Kumar.

```

## User prompt sent, batch 3

```
Generate exactly 5 synthetic students with these student IDs: S1011, S1012, S1013, S1014, S1015.
Programme assignment (use exactly): S1011=B.Tech CSE, S1012=B.Tech ECE, S1013=B.Tech CSE, S1014=B.Tech ECE, S1015=B.Tech CSE.
Rules:
- batch_year is 2023 or 2024 (mix them).
- cgpa between 5.0 and 9.8 with two decimals; most students between 6.5 and 8.8.
- "records" must contain exactly one entry for EACH course of the student's programme:
  B.Tech CSE courses: CS201 Data Structures, CS202 Database Systems, MA201 Mathematics III, HS201 Professional Communication.
  B.Tech ECE courses: EC201 Signals and Systems, EC202 Digital Electronics, MA202 Probability and Statistics.
- classes_held between 40 and 60; classes_attended <= classes_held; most students attend 75-98% of classes.
- internal_marks 0-40, external_marks 0-60 (total out of 100).
- result is PASS if internal_marks + external_marks >= 40, otherwise FAIL. Rarely (at most 1 in this batch) use ABSENT (external_marks null) or DETAINED (attendance below 75%, both marks null).
- Vary the data realistically: some strong students, some average, a few weak ones.
- Every record of a PASS or FAIL result MUST include integer internal_marks and external_marks.
- Every full_name must be unique and different from these already-used names: Amit Patel, Ankita Srivastava, Neha Choudhary, Nikhil Verma, Priya Gupta, Priyanka Jain, Rahul Sharma, Rohit Singh, Sandeep Kumar, Sneha Joshi.

```

## User prompt sent, batch 4

```
Generate exactly 5 synthetic students with these student IDs: S1016, S1017, S1018, S1019, S1020.
Programme assignment (use exactly): S1016=B.Tech ECE, S1017=B.Tech CSE, S1018=B.Tech ECE, S1019=B.Tech CSE, S1020=B.Tech ECE.
Rules:
- batch_year is 2023 or 2024 (mix them).
- cgpa between 5.0 and 9.8 with two decimals; most students between 6.5 and 8.8.
- "records" must contain exactly one entry for EACH course of the student's programme:
  B.Tech CSE courses: CS201 Data Structures, CS202 Database Systems, MA201 Mathematics III, HS201 Professional Communication.
  B.Tech ECE courses: EC201 Signals and Systems, EC202 Digital Electronics, MA202 Probability and Statistics.
- classes_held between 40 and 60; classes_attended <= classes_held; most students attend 75-98% of classes.
- internal_marks 0-40, external_marks 0-60 (total out of 100).
- result is PASS if internal_marks + external_marks >= 40, otherwise FAIL. Rarely (at most 1 in this batch) use ABSENT (external_marks null) or DETAINED (attendance below 75%, both marks null).
- Vary the data realistically: some strong students, some average, a few weak ones.
- Every record of a PASS or FAIL result MUST include integer internal_marks and external_marks.
- Every full_name must be unique and different from these already-used names: Amit Patel, Ankita Srivastava, Neha Choudhary, Nikhil Verma, Priya Gupta, Priyanka Jain, Rahul Sharma, Rajani Singh, Rajesh Kumar, Rajiv Chandra, Rohit Singh, Sandeep Kumar, Saurabh Mishra, Sneha Joshi, Sunita Yadav.

```

## User prompt sent, batch 5

```
Generate exactly 5 synthetic students with these student IDs: S1021, S1022, S1023, S1024, S1025.
Programme assignment (use exactly): S1021=B.Tech CSE, S1022=B.Tech ECE, S1023=B.Tech CSE, S1024=B.Tech ECE, S1025=B.Tech CSE.
Rules:
- batch_year is 2023 or 2024 (mix them).
- cgpa between 5.0 and 9.8 with two decimals; most students between 6.5 and 8.8.
- "records" must contain exactly one entry for EACH course of the student's programme:
  B.Tech CSE courses: CS201 Data Structures, CS202 Database Systems, MA201 Mathematics III, HS201 Professional Communication.
  B.Tech ECE courses: EC201 Signals and Systems, EC202 Digital Electronics, MA202 Probability and Statistics.
- classes_held between 40 and 60; classes_attended <= classes_held; most students attend 75-98% of classes.
- internal_marks 0-40, external_marks 0-60 (total out of 100).
- result is PASS if internal_marks + external_marks >= 40, otherwise FAIL. Rarely (at most 1 in this batch) use ABSENT (external_marks null) or DETAINED (attendance below 75%, both marks null).
- Vary the data realistically: some strong students, some average, a few weak ones.
- Every record of a PASS or FAIL result MUST include integer internal_marks and external_marks.
- Every full_name must be unique and different from these already-used names: Aarushi Jain, Amit Patel, Ankita Srivastava, Neha Choudhary, Neha Sharma, Nikhil Verma, Priya Gupta, Priyanka Jain, Rahul Sharma, Rajani Singh, Rajesh Kumar, Rajiv Chandra, Rohit Singh, Sahil Rastogi, Sandeep Kumar, Saurabh Mishra, Siddharth Joshi, Sneha Joshi, Sunita Yadav, Vivek Kumar.

```

## User prompt sent, batch 6

```
Generate exactly 5 synthetic students with these student IDs: S1026, S1027, S1028, S1029, S1030.
Programme assignment (use exactly): S1026=B.Tech ECE, S1027=B.Tech CSE, S1028=B.Tech ECE, S1029=B.Tech CSE, S1030=B.Tech ECE.
Rules:
- batch_year is 2023 or 2024 (mix them).
- cgpa between 5.0 and 9.8 with two decimals; most students between 6.5 and 8.8.
- "records" must contain exactly one entry for EACH course of the student's programme:
  B.Tech CSE courses: CS201 Data Structures, CS202 Database Systems, MA201 Mathematics III, HS201 Professional Communication.
  B.Tech ECE courses: EC201 Signals and Systems, EC202 Digital Electronics, MA202 Probability and Statistics.
- classes_held between 40 and 60; classes_attended <= classes_held; most students attend 75-98% of classes.
- internal_marks 0-40, external_marks 0-60 (total out of 100).
- result is PASS if internal_marks + external_marks >= 40, otherwise FAIL. Rarely (at most 1 in this batch) use ABSENT (external_marks null) or DETAINED (attendance below 75%, both marks null).
- Vary the data realistically: some strong students, some average, a few weak ones.
- Every record of a PASS or FAIL result MUST include integer internal_marks and external_marks.
- Every full_name must be unique and different from these already-used names: Aarushi Jain, Amit Patel, Ankita Srivastava, Ankur Mishra, Neha Chawla, Neha Choudhary, Neha Sharma, Nikhil Verma, Priya Gupta, Priyanka Jain, Rahul Sharma, Rajani Singh, Rajesh Kumar, Rajiv Chandra, Rakesh Kumar, Rohit Agarwal, Rohit Singh, Sahil Rastogi, Sandeep Kumar, Saurabh Mishra, Siddharth Joshi, Sneha Joshi, Sneha Sharma, Sunita Yadav, Vivek Kumar.

```

## User prompt sent, batch 7

```
Generate exactly 5 synthetic students with these student IDs: S1031, S1032, S1033, S1034, S1035.
Programme assignment (use exactly): S1031=B.Tech CSE, S1032=B.Tech ECE, S1033=B.Tech CSE, S1034=B.Tech ECE, S1035=B.Tech CSE.
Rules:
- batch_year is 2023 or 2024 (mix them).
- cgpa between 5.0 and 9.8 with two decimals; most students between 6.5 and 8.8.
- "records" must contain exactly one entry for EACH course of the student's programme:
  B.Tech CSE courses: CS201 Data Structures, CS202 Database Systems, MA201 Mathematics III, HS201 Professional Communication.
  B.Tech ECE courses: EC201 Signals and Systems, EC202 Digital Electronics, MA202 Probability and Statistics.
- classes_held between 40 and 60; classes_attended <= classes_held; most students attend 75-98% of classes.
- internal_marks 0-40, external_marks 0-60 (total out of 100).
- result is PASS if internal_marks + external_marks >= 40, otherwise FAIL. Rarely (at most 1 in this batch) use ABSENT (external_marks null) or DETAINED (attendance below 75%, both marks null).
- Vary the data realistically: some strong students, some average, a few weak ones.
- Every record of a PASS or FAIL result MUST include integer internal_marks and external_marks.
- Every full_name must be unique and different from these already-used names: Aarti Chauhan, Aarushi Jain, Amit Patel, Ankita Srivastava, Ankur Mishra, Neha Chawla, Neha Choudhary, Neha Sharma, Nikhil Verma, Priya Gupta, Priyanka Jain, Rahul Sharma, Rahul Verma, Rajani Singh, Rajesh Kumar, Rajiv Chandra, Rakesh Kumar, Rohini Sharma, Rohit Agarwal, Rohit Singh, Sahil Rastogi, Sandeep Kumar, Saurabh Mishra, Siddharth Joshi, Sneha Joshi, Sneha Sharma, Sneha Verma, Sunita Yadav, Vivek Kumar.

```
