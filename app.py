import os
import json
from flask import Flask, render_template, request, jsonify
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from youtube_transcript_api import YouTubeTranscriptApi, TranscriptsDisabled, NoTranscriptFound
import google.generativeai as genai

# ==================== Configuration ====================
GEMINI_API_KEY = os.getenv("GOOGLE_API_KEY", "YOUR_GEMINI_API_KEY")
TOKEN_FILE = "token_tracker.json"
TOKEN_LIMIT = 950_000  # Slightly below 1M to stay safe

# ==================== App Init ====================
app = Flask(__name__)
limiter = Limiter(get_remote_address, app=app, default_limits=["10 per day"])

try:
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel('gemini-2.5-flash')
except Exception as e:
    print(f"Error configuring Generative AI: {e}")
    model = None

# ==================== Helpers ====================
def load_token_count():
    if not os.path.exists(TOKEN_FILE):
        return 0
    with open(TOKEN_FILE, "r") as f:
        return json.load(f).get("tokens_used", 0)

def save_token_count(count):
    with open(TOKEN_FILE, "w") as f:
        json.dump({"tokens_used": count}, f)

def estimate_tokens(prompt):
    return int(len(prompt.split()) * 1.5)

def get_video_id(youtube_url):
    if "v=" in youtube_url:
        return youtube_url.split("v=")[1].split("&")[0]
    elif "youtu.be/" in youtube_url:
        return youtube_url.split("youtu.be/")[1].split("?")[0]
    return None

def get_transcript(video_id):
    try:
        yt_api = YouTubeTranscriptApi()
        transcript_list = yt_api.list(video_id)
        transcript = None

        try:
            transcript = transcript_list.find_transcript(['en', 'en-US', 'en-GB'])
        except NoTranscriptFound:
            try:
                transcript = transcript_list.find_generated_transcript(['en', 'en-US', 'en-GB'])
            except NoTranscriptFound:
                for t in transcript_list:
                    transcript = t
                    break
                if not transcript:
                    return None, "No transcripts available for this video."

        transcript_data = transcript.fetch()
        full_transcript = " ".join([item.text for item in transcript_data])
        return full_transcript, None

    except TranscriptsDisabled:
        return None, "Transcripts are disabled for this video."
    except NoTranscriptFound:
        return None, "No transcripts were found for this video in any language."
    except Exception as e:
        return None, f"An unexpected error occurred: {str(e)}"

def generate_blog_post(transcript, tone):
    if not model:
        return None, "Generative AI model is not configured."

    prompt = f"""
    You are an experienced and skilled **ghostwriter** specializing in creating engaging blog content.
    Your task is to take the provided YouTube video transcript and transform it into a **professional, clear, and highly readable blog post**.

    The tone of this article should be **{tone}**.

    **Here's the transcript:**
    "{transcript}"

    **Please structure the blog post with the following elements:**

    **Title:**
    [Generate a catchy and SEO-friendly blog post title.]

    **Summary:**
    [2–3 sentence summary hooking the reader.]

    **Blog Body:**
    - **Introduction**
    - **Main Body:** Use clear H2/H3 headings, bold terms, bullet lists, etc.
    - **Conclusion**

    **Tags:**
    [5–7 SEO tags, comma-separated.]
    """

    try:
        response = model.generate_content(prompt)
        return response.text, None
    except Exception as e:
        return None, str(e)

# ==================== Routes ====================
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/generate', methods=['POST'])
@limiter.limit("5 per day")  # Limit per IP
def generate():
    data = request.get_json()
    youtube_url = data.get('url')
    tone = data.get('tone', 'Casual')

    if not youtube_url:
        return jsonify({'error': 'YouTube URL is required.'}), 400

    video_id = get_video_id(youtube_url)
    if not video_id:
        return jsonify({'error': 'Invalid YouTube URL provided.'}), 400

    transcript, error = get_transcript(video_id)
    if error:
        return jsonify({'error': f'Failed to fetch transcript: {error}'}), 500

    prompt_preview = f"The tone is {tone}. Transcript: \"{transcript}\""
    estimated = estimate_tokens(prompt_preview)
    current_tokens = load_token_count()

    if current_tokens + estimated > TOKEN_LIMIT:
        return jsonify({'error': 'API quota exceeded. Please try again later.'}), 429

    blog_content, error = generate_blog_post(transcript, tone)
    if error:
        return jsonify({'error': f'Failed to generate blog post: {error}'}), 500

    save_token_count(current_tokens + estimated)
    return jsonify({'blog': blog_content})

# ==================== Entry ====================
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080, debug=True)
