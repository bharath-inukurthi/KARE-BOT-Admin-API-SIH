import os
import logging
import re
import time
import boto3
import pdfplumber
from PyPDF2 import PdfReader, PdfWriter
from fastapi.exceptions import HTTPException
from fastapi import FastAPI, File, UploadFile
from dotenv import load_dotenv
from pdf2jpg import pdf2jpg
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from utils import Data_extractor,TimeTableProcessor,inverse_course_mapping,TimetableDB,ZipPDFProcessor
import pandas as pd
import imaplib
import email
from email.header import decode_header
from email.utils import parsedate_to_datetime
import io
from bs4 import BeautifulSoup
from markitdown import MarkItDown
import google.generativeai as genai
from PIL import Image
import fitz
import tempfile
import shutil
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker,declarative_base
from sqlalchemy import text,Column,String
import yagmail
import aiohttp
import asyncio
import os
from datetime import datetime
from prompt import prompts
import requests
from contextlib import asynccontextmanager
load_dotenv()



# Set up logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# Initialize FastAPI
app = FastAPI()

DATABASE_URL = os.environ.get("supabase_uri_non_async")

API_URL_1=os.getenv("API_URL_1")

vectorstore=os.getenv("RETRIEVE_URL")
# Email credentials
EMAIL_USER = os.getenv("EMAIL_USER")  # Change this to your email
EMAIL_PASS = os.getenv("EMAIL_PASS")      # Use an app password if needed
IMAP_SERVER = os.getenv("IMAP_SERVER")       # Change for other providers
TARGET_EMAIL = os.getenv("SENDER_EMAIL")# The sender's email to filter messages
SUPERMEMORY_API=os.getenv("SUPERMEMORY_API")
GEMINI_API=os.getenv("GEMINI_API")
      # Folder to save attachments
ATTACHMENT_DIR = "circulars"

md=MarkItDown(enable_plugins=False)

genai.configure(api_key=GEMINI_API)

model = genai.GenerativeModel("gemini-2.0-flash-001")

Base = declarative_base()

class SupermemoryRecord(Base):
    __tablename__ = "supermemory_records"
    memory_id = Column(String, primary_key=True)
    subject = Column(String, nullable=False)
class Feedback(BaseModel):
    mail:str
    feedback:str
    name:str



engine = create_engine(DATABASE_URL, echo=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)



# Hugging Face embedding model
def store_email(doc,time_stamp):
    pass

    



# AWS S3 Configuration
r2_client = boto3.client(
    "s3",
    endpoint_url=os.getenv("r2_ENDPOINT"),
    aws_access_key_id=os.getenv("r2_ACCESS_KEY_ID"),
    aws_secret_access_key=os.getenv("r2_SECRET_ACCESS_KEY"),
    region_name=os.getenv("r2_REGION"),
)
course_mapping={v:k for k,v in inverse_course_mapping.items()}

image_output="images"
UPLOAD_FOLDER = "uploads"
EXTRACTED_FOLDER = "extracted_pages"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(EXTRACTED_FOLDER, exist_ok=True)
os.makedirs(image_output, exist_ok=True)



@asynccontextmanager
async def lifespan(app: FastAPI):
    # Start the first keep_alive task (every 11 minutes)
    asyncio.create_task(keep_alive(API_URL_1, 660))


@app.get("/health")
async def health_check():
    return {"status": "keeping live"}

async def keep_alive(api_url: str, interval_seconds: int):
    #Asynchronously pings the API every 11 minutes.
    while True:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(api_url) as response:
                    logging.info(f"Pinged API: {response.status}")
        except Exception as e:
            logging.error(f"Error pinging API: {e}")
        await asyncio.sleep(interval_seconds)


@app.post("/upload-shchedule-to-DB/")
def upload_pdf(file: UploadFile = File(...)):
    """Endpoint to upload and process a timetable PDF."""
    try:
        pdf_path = os.path.join(UPLOAD_FOLDER, file.filename)
        with open(pdf_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        # Process PDF
        processor = ZipPDFProcessor(pdf_path, prompts)
        logger.info("About to start process_zip()")
        data = processor.process_zip()
        logger.info("Finished process_zip()")
        
        dbs = TimetableDB(data["course"],data["schedule"])

        # Update database
        engine = create_engine(DATABASE_URL)
        # Use `engine.connect()` in a `with` statement
        with engine.connect() as connection:
            for name, df in dbs.items():
                df.to_sql(name, con=connection, if_exists='replace', index=False)
        os.remove(pdf_path)
        return {"message": "Timetable processed successfully!"}
    except Exception as e:
        return {"message": e}
    

@app.post("/upload-cabins-to-DB")
def upload_cabin_data(file: UploadFile = File(...)):
    try:
        pdf_path = os.path.join(UPLOAD_FOLDER, file.filename)
        with open(pdf_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        with pdfplumber.open(pdf_path) as pdf_file:
            tables=[]
            for page in pdf_file.pages:
                lst=[]
                table=page.extract_tables()
                for row in table[0][1:]:
                    lst.append({"Faculty":row[1],
                          "cabin":row[-1]})
                tables.append(pd.DataFrame(lst))
        df=pd.concat(tables,ignore_index=True)
        engine = create_engine(DATABASE_URL)
        with engine.connect() as connection:
            df.to_sql("cabin_db", con=connection, if_exists='replace', index=False)
        os.remove(pdf_path)
        return {"message":"upload successfull"}
    except Exception as e:
        return {"error": e}
    


@app.post("/upload-files-to-r2/")
def upload_pdf(folder: str = "", file: UploadFile = File(...)):
    """Uploads a PDF file, extracts pages, renames them, and uploads to S3."""
    pdf_path = os.path.join(UPLOAD_FOLDER, file.filename)
    with open(pdf_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    logger.info(f"File uploaded: {file.filename}, saved to {pdf_path}")

    # Process and upload extracted pages
    process_pdf_and_upload(pdf_path, folder)
    os.remove(f"{UPLOAD_FOLDER}/{file.filename}")
    return {"message": "Upload successful"}


def process_pdf_and_upload(pdf_path: str, r2_folder: str):
    """Extracts text, finds patterns, splits into separate PDFs, renames, and uploads."""

    section_pattern = r'(\d{2})\s*S\s*(\d{2})'
    calendar_pattern=r'\b(Odd|Even) Semester\b'

    if r2_folder=="Forms":
        upload_to_r2(pdf_path, f"{r2_folder}/{os.path.basename(pdf_path)}")
    else:

        try:
            with pdfplumber.open(pdf_path) as pdf:
                for page_num, page in enumerate(pdf.pages, start=1):
                    
                    text = page.extract_text()[:200] if page.extract_text() else ""

                    # Extract patterns
                    if r2_folder == "Time-Tables":
                        if page_num==1:
                            continue
                        section_match = re.search(section_pattern, text)
                        if section_match:
                            year="II" if section_match.group(1) =="24" else "III"
                            section=section_match.group(2)
                        print(f"text:{text}")
                        
                        new_file=f"{year}-year-S{section}"
                    elif r2_folder=="Calenders":
                        calender_match = re.search(calendar_pattern, text)
                        calender=calender_match.group(1) if calender_match else "Unknown"

                        new_file=f"{calender}-Semester"
                # Extract and save the page as a new PDF
                    logger.info("entering save as pdf")
                    extracted_page_path = save_page_as_pdf(pdf_path, page_num,new_file)

                # Upload to S3
                    logger.info("entering upload")
                    upload_to_r2(extracted_page_path, f"{r2_folder}/{os.path.basename(extracted_page_path)}")
                    shutil.rmtree(f"{image_output}/{new_file}.pdf_dir")
                    os.remove(f"{EXTRACTED_FOLDER}/{new_file}.pdf")

        except Exception as e:
            logger.error(f"Error processing file {pdf_path}: {e}")


def save_page_as_pdf(pdf_path: str, page_number: int,file_path:str) -> str:
    """Extracts a single page from a PDF and saves it as a separate PDF."""
    output_pdf_path = os.path.join(EXTRACTED_FOLDER, f"{file_path}.pdf")
    logger.info("inside")
    try:
        reader = PdfReader(pdf_path)
        logger.info("reading")
        writer = PdfWriter()
        writer.add_page(reader.pages[page_number - 1])

        with open(output_pdf_path, "wb") as output_pdf:
            logger.info("writing")
            writer.write(output_pdf)
        pdf2jpg.convert_pdf2jpg(output_pdf_path,image_output,pages="ALL")
        converted_files = os.listdir(f"{image_output}/{file_path}.pdf_dir")
        logger.info(f"listing: {converted_files}")
        for file in converted_files:
            if file.endswith(".jpg"):
                logger.info(file)
                old_path = os.path.join(f"{image_output}/{file_path}.pdf_dir", file)
                new_path = os.path.join(f"{image_output}/{file_path}.pdf_dir", f"{file_path}.jpg")  # Set custom filename
                os.rename(old_path, new_path)
                logger.info(f"Renamed: {old_path} -> {new_path}")
                return new_path

    except Exception as e:
        logger.info(f"Error saving page {page_number}: {e}")
        return ""


def upload_to_r2(file_path: str, r2_key: str):
    """Uploads a file to r2."""
    bucket_name = os.getenv("r2_BUCKET_NAME")
    logger.info("inside upload")
    try:
        r2_client.upload_file(file_path, bucket_name, r2_key)
        logger.info(f"Uploaded {file_path} to S3 as {r2_key}")
    except Exception as e:
        logger.error(f"Error uploading {file_path} to S3: {e}")


# --- Upload to r2 from memory (streaming) ---
def upload_to_r2_streaming(payload_bytes: bytes, r2_key: str, metadata: dict):
    bucket_name = os.getenv("r2_BUCKET_NAME")

    stream = io.BytesIO(payload_bytes)
    r2_client.upload_fileobj(
        Fileobj=stream,
        Bucket=bucket_name,
        Key=r2_key,
        ExtraArgs={"Metadata": {k.lower(): v for k, v in metadata.items()}}
    )
    logging.info(f"✅ Uploaded: {r2_key}")

# Utility functions
def clean_filename(filename):
    if filename:
        decoded_filename, encoding = decode_header(filename)[0]
        if isinstance(decoded_filename, bytes):
            decoded_filename = decoded_filename.decode(encoding or "utf-8", errors="ignore")
        return re.sub(r'^[^a-zA-Z]+', '', decoded_filename)
    return None

def clean_email(email_content):
    forward_headers = re.findall(r"---------- Forwarded message ---------.*?To:.*?\n", email_content, re.DOTALL)
    closings = ["Regards", "Thanking you", "Thanks", "Sincerely", "Best regards", "With Regards", "Thank you", "Thanks"]
    if forward_headers:
        last_header_pos = email_content.rfind(forward_headers[-1])
        last_email = email_content[last_header_pos + len(forward_headers[-1]):].strip()
    else:
        last_email = email_content
        greetings = ["Dear", "Respected", "Hello", "Hi"]
        all_greetings = []
        for greeting in greetings:
            pattern = fr"{greeting}\s+[^\n]+"
            matches = re.finditer(pattern, last_email)
            for match in matches:
                all_greetings.append((match.start(), match.group(0)))
        if all_greetings:
            all_greetings.sort()
            last_greeting_pos, _ = all_greetings[-1]
            last_email = last_email[last_greeting_pos:]

    match = re.search(r"(Dear|Respected|Hello|Hi)\s+[^\n]+", last_email)
    if match:
        start = match.start()
        for closing in closings:
            close_match = re.search(closing, last_email[start:])
            if close_match:
                end = start + close_match.end()
                return last_email[start:end].strip()
        return last_email[start:].strip()
    return last_email.strip()

# Unified Processor
def process_emails_combined():
    mail = imaplib.IMAP4_SSL(IMAP_SERVER)
    mail.login(EMAIL_USER, EMAIL_PASS)
    mail.select("inbox")

    status, email_ids = mail.search(None, f'(UNSEEN FROM "{TARGET_EMAIL}")')
    email_ids = email_ids[0].split()



    for num in reversed(email_ids):
        status, data = mail.fetch(num.decode(), "(RFC822)")
        for response_part in data:
            if not isinstance(response_part, tuple): continue
            msg = email.message_from_bytes(response_part[1])

            sender_raw = msg.get("From")
            match = re.search(r'<?([\w\.-]+@[\w\.-]+)>?', sender_raw)
            sender = match.group(1) if match else ""
            if "@klu.ac.in" not in sender.lower():
                continue
            subject, encoding = decode_header(msg["Subject"])[0]
            if isinstance(subject, bytes):
                subject = subject.decode(encoding or "utf-8", errors="ignore")

            raw_date = msg["Date"]
                     
            dt=datetime.strptime(raw_date,'%a, %d %b %Y %H:%M:%S %z')
            time_stamp=dt.timestamp()*1000
            parsed_date = parsedate_to_datetime(raw_date)
            file_date = parsed_date.strftime("%Y-%m-%d")
            dt = file_date.split("-")[-1]
            before_date = file_date.replace(dt, str(int(dt) + 1))
            after_date = file_date.replace(dt, str(int(dt) - 1))
            date_str = parsed_date.strftime("%B-%Y-%d")
            month_str = parsed_date.strftime("%B")

            email_text = ""
            has_text = False
            for part in msg.walk():
                content_type = part.get_content_type()
                if content_type == "text/plain" and not has_text:
                    charset = part.get_content_charset() or "utf-8"
                    email_text += part.get_payload(decode=True).decode(charset, errors="ignore")
                    has_text = True
                elif content_type == "text/html" and not has_text:
                    charset = part.get_content_charset() or "utf-8"
                    html = part.get_payload(decode=True).decode(charset, errors="ignore")
                    email_text += BeautifulSoup(html, "html.parser").get_text()
                    has_text = True

            attachment_text = ""
            attachment_keys = []
            json_metadata = {
                "received_on": date_str, "before_date": before_date, "after_date": after_date,
                "received_by": sender, "subject": subject, "source": "Mail", "has_attachment": 0
            }

            for part in msg.walk():
                if part.get_content_maintype() == "multipart": continue
                if not part.get("Content-Disposition"): continue
                filename = clean_filename(part.get_filename())
                if not filename: continue

                file_ext = filename.split(".")[-1].lower()
                payload = part.get_payload(decode=True)
                save_path = os.path.join(ATTACHMENT_DIR, filename)
                attachment_keys.append(f"Circulars/{file_date}_{filename}")
                attachment_text += f"\n# attachment key : {attachment_keys[-1]}\n"

                if file_ext == "pdf":
                    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as temp_file:
                        temp_file.write(payload)
                        temp_file_path = temp_file.name

                    try:
                        doc = fitz.open(temp_file_path)
                        temp_image_dir = os.path.join(ATTACHMENT_DIR, f"{file_date}_{filename}_pages")
                        os.makedirs(temp_image_dir, exist_ok=True)

                        for i, page in enumerate(doc):
                            pix = page.get_pixmap(dpi=300)
                            img_path = os.path.join(temp_image_dir, f"page_{i + 1}.jpg")
                            pix.save(img_path)

                            with Image.open(img_path) as content:
                                response = model.generate_content([prompts["extract"],
                                    content
                                ])
                                attachment_text += response.text.replace("```markdown", "").replace("```", "")

                        shutil.rmtree(temp_image_dir)

                    except Exception as e:
                        logging.error(f"Error processing PDF {filename}: {e}")
                    finally:
                        logging.info(temp_file_path)
                        doc.close()
                        os.remove(temp_file_path)
                elif file_ext in ["jpg", "jpeg", "png"]:
                    response = model.generate_content(contents=[
                        {
                            "parts": [
                                {"inline_data": {"mime_type": f"image/{file_ext}", "data": payload}},
                                {"text": prompts["extract"]}
                            ]
                        }
                    ])
                    attachment_text += response.text.replace("```markdown", "").replace("```", "")
                else:
                    with tempfile.NamedTemporaryFile(delete=False, suffix=f".{file_ext}") as temp_file:
                        temp_file.write(payload)
                        temp_file_path = temp_file.name
                    response = md.convert(temp_file_path)
                    attachment_text += response.text_content
                    os.remove(temp_file_path)
                r2_key = f"Circulars/{file_date}:::{filename}"
                logging.info(f"[UPLOAD] {r2_key}")
                upload_to_r2_streaming(payload, r2_key, {"month": month_str, "date": date_str})
                logging.info(f"uploaded:{r2_key}")
            if attachment_keys:
                json_metadata["has_attachment"] = 1
                json_metadata["attachments"] = [{"attachment key": key, "link": "get it from attachment_fetcher", "index": i+1} for i, key in enumerate(attachment_keys)]

            body = clean_email(email_text)
            doc = f"<START>\n{json_metadata}\n# Mail text:\n{body}\n\n{attachment_text}\n<END>"
            payload = {
                "doc_text": doc,
                "timestamp": time_stamp
                # "metadata": {"custom_key": "value"}  # optional
            }

            r = requests.post(f"{vectorstore}/add-doc", json=payload)
            logging.info(f"{r.status_code=}, {r.text=}")
#            memory = client.memories.add(content=doc)
#            with SessionLocal as session:
#                record = SupermemoryRecord(
#                    memory_id=memory.id,
#                    subject=subject
#                )
#                session.add(record)
            logging.info(f"added to supermemory")


            # If sender is specific, also upload mail body

            time.sleep(0.5)

    mail.logout()
    return {"status": "✅ Combined processing complete"}

# Endpoint
@app.post("/upload-emails")
def trigger_combined_email_processing():
    try:
        return process_emails_combined()
    except Exception as e:
        logging.exception("❌ Error during combined email processing")
        return {"error": str(e)}

@app.post("/feedbback")
def send_feedback(feedback:Feedback):
    try:
        yag=yagmail.SMTP(EMAIL_USER,EMAIL_PASS)
        yag.send(
            to='bharathkare276@gmail.com',
            subject=f"feedback from {feedback.name}",
            contents=f"""Mail {feedback.mail}
    
    {feedback.feedback}"""
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"{str(e)}")

    return JSONResponse({"Response":"Feedback sent successfully!"})
