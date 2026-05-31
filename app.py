import os
import uuid
import sqlite3
import shutil
import glob
import socket
from datetime import datetime
from urllib.parse import urlparse

import requests
from flask import (
    Flask, request, redirect, url_for,
    send_from_directory, render_template_string,
    abort, session
)
from werkzeug.utils import secure_filename


# ============================================================
# CẤU HÌNH APP
# ============================================================

app = Flask(__name__)

# Khi chạy local: dữ liệu nằm cùng thư mục code.
# Khi đưa lên hosting/VPS/Render: đặt biến môi trường DATA_DIR để dữ liệu nằm trong ổ lưu trữ bền vững.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", BASE_DIR)
os.makedirs(DATA_DIR, exist_ok=True)

DB_FILE = os.path.join(DATA_DIR, "thu_vien_video.db")
VIDEO_FOLDER = os.path.join(DATA_DIR, "video_storage")

MAX_VIDEO_BYTES = int(os.environ.get("MAX_VIDEO_BYTES", 2 * 1024 * 1024 * 1024))  # Mặc định 2GB

app.config["VIDEO_FOLDER"] = VIDEO_FOLDER
app.config["MAX_CONTENT_LENGTH"] = MAX_VIDEO_BYTES

# Khi deploy online, đổi mật khẩu bằng biến môi trường ADMIN_PASSWORD trên hosting.
# Không nên hard-code mật khẩu thật trong code public.
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "06122004")

# Khi deploy online, đặt SECRET_KEY bằng biến môi trường SECRET_KEY.
app.secret_key = os.environ.get("SECRET_KEY", "doi_chuoi_bi_mat_nay_neu_muon")

ALLOWED_EXTENSIONS = {"mp4", "mkv", "avi", "mov", "wmv", "flv", "webm"}

VIDEO_CONTENT_TYPES = {
    "video/mp4": "mp4",
    "video/webm": "webm",
    "video/x-matroska": "mkv",
    "video/quicktime": "mov",
    "video/x-msvideo": "avi",
    "video/x-ms-wmv": "wmv",
    "video/x-flv": "flv",
}


# ============================================================
# DATABASE
# ============================================================

def tao_thu_muc_luu_video():
    if not os.path.exists(VIDEO_FOLDER):
        os.makedirs(VIDEO_FOLDER)


def ket_noi_db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def them_cot_neu_chua_co(conn, ten_bang, ten_cot, cau_lenh_them):
    columns = conn.execute(f"PRAGMA table_info({ten_bang})").fetchall()
    ds_cot = [col["name"] for col in columns]

    if ten_cot not in ds_cot:
        conn.execute(cau_lenh_them)
        conn.commit()


def khoi_tao_db():
    conn = ket_noi_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS videos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            collection TEXT,
            folder_name TEXT,
            topic TEXT NOT NULL,
            genre TEXT,
            status TEXT,
            note TEXT,
            filename TEXT NOT NULL,
            original_name TEXT,
            source_type TEXT,
            source_url TEXT,
            created_at TEXT
        )
    """)

    conn.commit()

    them_cot_neu_chua_co(
        conn,
        "videos",
        "collection",
        "ALTER TABLE videos ADD COLUMN collection TEXT DEFAULT 'Chưa phân loại'"
    )

    them_cot_neu_chua_co(
        conn,
        "videos",
        "folder_name",
        "ALTER TABLE videos ADD COLUMN folder_name TEXT DEFAULT ''"
    )

    them_cot_neu_chua_co(
        conn,
        "videos",
        "source_type",
        "ALTER TABLE videos ADD COLUMN source_type TEXT DEFAULT 'upload'"
    )

    them_cot_neu_chua_co(
        conn,
        "videos",
        "source_url",
        "ALTER TABLE videos ADD COLUMN source_url TEXT DEFAULT ''"
    )

    conn.execute("""
        UPDATE videos
        SET collection = 'Chưa phân loại'
        WHERE collection IS NULL OR TRIM(collection) = ''
    """)

    conn.execute("""
        UPDATE videos
        SET source_type = 'upload'
        WHERE source_type IS NULL OR TRIM(source_type) = ''
    """)

    conn.commit()
    conn.close()


# ============================================================
# HÀM PHỤ TRỢ
# ============================================================

def da_dang_nhap_admin():
    return session.get("admin") is True


def file_hop_le(filename):
    if "." not in filename:
        return False

    ext = filename.rsplit(".", 1)[1].lower()
    return ext in ALLOWED_EXTENSIONS


def link_hop_le(url):
    parsed = urlparse(url)
    return parsed.scheme in ["http", "https"] and parsed.netloc != ""


def lay_duoi_file_tu_url(url):
    path = urlparse(url).path

    if "." not in path:
        return ""

    ext = path.rsplit(".", 1)[1].lower()

    if ext in ALLOWED_EXTENSIONS:
        return ext

    return ""


def la_link_file_truc_tiep(url):
    return lay_duoi_file_tu_url(url) != ""


def tao_ten_thu_muc_an_toan(ten_thu_muc):
    ten = secure_filename(ten_thu_muc)

    if not ten:
        ten = "thu_muc_video"

    return ten


def tao_duong_dan_video_an_toan(filename_luu):
    duong_dan = os.path.abspath(os.path.join(VIDEO_FOLDER, filename_luu))
    kho_goc = os.path.abspath(VIDEO_FOLDER)

    if os.path.commonpath([duong_dan, kho_goc]) != kho_goc:
        raise ValueError("Đường dẫn video không hợp lệ.")

    return duong_dan


def tao_thu_muc_bo_phim(collection):
    folder_name = tao_ten_thu_muc_an_toan(collection)
    folder_path = os.path.join(VIDEO_FOLDER, folder_name)

    if not os.path.exists(folder_path):
        os.makedirs(folder_path)

    return folder_name, folder_path


def lay_danh_sach_chu_de():
    conn = ket_noi_db()
    rows = conn.execute("""
        SELECT DISTINCT topic
        FROM videos
        WHERE topic IS NOT NULL AND TRIM(topic) != ''
        ORDER BY topic
    """).fetchall()
    conn.close()

    return [row["topic"] for row in rows]


def lay_danh_sach_the_loai():
    conn = ket_noi_db()
    rows = conn.execute("""
        SELECT DISTINCT genre
        FROM videos
        WHERE genre IS NOT NULL AND TRIM(genre) != ''
        ORDER BY genre
    """).fetchall()
    conn.close()

    return [row["genre"] for row in rows]


def lay_danh_sach_thu_muc_phim():
    conn = ket_noi_db()
    rows = conn.execute("""
        SELECT DISTINCT collection
        FROM videos
        WHERE collection IS NOT NULL AND TRIM(collection) != ''
        ORDER BY collection
    """).fetchall()
    conn.close()

    return [row["collection"] for row in rows]


def lay_video_theo_id(video_id):
    conn = ket_noi_db()
    video = conn.execute(
        "SELECT * FROM videos WHERE id = ?",
        (video_id,)
    ).fetchone()
    conn.close()

    return video


def xoa_thu_muc_neu_rong(duong_dan_file):
    try:
        thu_muc = os.path.dirname(duong_dan_file)

        if os.path.abspath(thu_muc) == os.path.abspath(VIDEO_FOLDER):
            return

        if os.path.exists(thu_muc) and not os.listdir(thu_muc):
            os.rmdir(thu_muc)

    except Exception:
        pass


def di_chuyen_video_sang_thu_muc_moi(video, collection_moi):
    folder_name_moi, _ = tao_thu_muc_bo_phim(collection_moi)

    filename_cu = video["filename"]
    duong_dan_cu = tao_duong_dan_video_an_toan(filename_cu)

    ten_file = os.path.basename(filename_cu)
    filename_moi = os.path.join(folder_name_moi, ten_file).replace("\\", "/")
    duong_dan_moi = tao_duong_dan_video_an_toan(filename_moi)

    if os.path.exists(duong_dan_cu):
        if os.path.abspath(duong_dan_cu) != os.path.abspath(duong_dan_moi):
            shutil.move(duong_dan_cu, duong_dan_moi)
            xoa_thu_muc_neu_rong(duong_dan_cu)

        return filename_moi, folder_name_moi

    return filename_cu, folder_name_moi


def lay_ip_lan():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


# ============================================================
# LƯU VIDEO TỪ MÁY
# ============================================================

def luu_file_upload(file, folder_name):
    original_name = secure_filename(file.filename)

    if not original_name:
        raise ValueError("Tên file không hợp lệ.")

    if not file_hop_le(original_name):
        raise ValueError("Định dạng video không hợp lệ.")

    ext = original_name.rsplit(".", 1)[1].lower()
    filename_chi_file = f"{uuid.uuid4().hex}.{ext}"
    filename_luu_db = os.path.join(folder_name, filename_chi_file).replace("\\", "/")
    save_path = tao_duong_dan_video_an_toan(filename_luu_db)

    file.save(save_path)

    return filename_luu_db, original_name


# ============================================================
# TẢI VIDEO TỪ LINK TRỰC TIẾP
# ============================================================

def tai_link_truc_tiep(url, folder_name):
    if not link_hop_le(url):
        raise ValueError("Link không hợp lệ. Link phải bắt đầu bằng http hoặc https.")

    headers = {
        "User-Agent": "Mozilla/5.0"
    }

    response = requests.get(url, stream=True, timeout=60, headers=headers)
    response.raise_for_status()

    content_length = response.headers.get("Content-Length")

    if content_length and int(content_length) > MAX_VIDEO_BYTES:
        raise ValueError("Video quá lớn. Giới hạn hiện tại là 2GB.")

    ext = lay_duoi_file_tu_url(url)

    if not ext:
        content_type = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
        ext = VIDEO_CONTENT_TYPES.get(content_type, "mp4")

    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Định dạng video từ link không được hỗ trợ.")

    filename_chi_file = f"{uuid.uuid4().hex}.{ext}"
    filename_luu_db = os.path.join(folder_name, filename_chi_file).replace("\\", "/")
    save_path = tao_duong_dan_video_an_toan(filename_luu_db)

    tong_da_tai = 0

    try:
        with open(save_path, "wb") as f:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue

                tong_da_tai += len(chunk)

                if tong_da_tai > MAX_VIDEO_BYTES:
                    raise ValueError("Video quá lớn. Giới hạn hiện tại là 2GB.")

                f.write(chunk)

    except Exception:
        if os.path.exists(save_path):
            os.remove(save_path)
        raise

    ten_goc = os.path.basename(urlparse(url).path) or "video_tai_tu_link"

    return filename_luu_db, ten_goc


# ============================================================
# TẢI VIDEO BẰNG YT-DLP
# ============================================================

def tai_bang_ytdlp(url, folder_name):
    if not link_hop_le(url):
        raise ValueError("Link không hợp lệ. Link phải bắt đầu bằng http hoặc https.")

    try:
        import yt_dlp
    except ImportError:
        raise RuntimeError("Chưa cài yt-dlp. Hãy chạy: pip install yt-dlp")

    folder_path = os.path.join(VIDEO_FOLDER, folder_name)
    ma_file = uuid.uuid4().hex
    outtmpl = os.path.join(folder_path, f"{ma_file}.%(ext)s")

    ydl_opts = {
        "outtmpl": outtmpl,
        "format": "best[ext=mp4]/best",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }

    before_files = set(glob.glob(os.path.join(folder_path, f"{ma_file}.*")))

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)

    except Exception as e:
        raise RuntimeError(f"Không thể tải video từ link này. Chi tiết lỗi: {e}")

    after_files = set(glob.glob(os.path.join(folder_path, f"{ma_file}.*")))
    new_files = list(after_files - before_files)

    if not new_files:
        possible_files = glob.glob(os.path.join(folder_path, f"{ma_file}.*"))
        new_files = possible_files

    if not new_files:
        raise RuntimeError("Đã tải nhưng không tìm thấy file video.")

    file_path = max(new_files, key=os.path.getmtime)
    ten_file = os.path.basename(file_path)
    ext = ten_file.rsplit(".", 1)[-1].lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"File tải về có định dạng .{ext}, hiện chưa hỗ trợ.")

    kich_thuoc = os.path.getsize(file_path)

    if kich_thuoc > MAX_VIDEO_BYTES:
        os.remove(file_path)
        raise ValueError("Video quá lớn. Giới hạn hiện tại là 2GB.")

    filename_luu_db = os.path.join(folder_name, ten_file).replace("\\", "/")
    original_name = info.get("title") or "video_tai_tu_link"

    return filename_luu_db, original_name


def tai_video_tu_link(url, folder_name):
    if la_link_file_truc_tiep(url):
        return tai_link_truc_tiep(url, folder_name)

    return tai_bang_ytdlp(url, folder_name)


# ============================================================
# HTML TRANG CHÍNH
# ============================================================

INDEX_HTML = """
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <title>Kho lưu trữ video cá nhân</title>

    <style>
        * {
            box-sizing: border-box;
            font-family: Arial, sans-serif;
        }

        body {
            margin: 0;
            background: #eef5ff;
            color: #1f2937;
        }

        .header {
            background: linear-gradient(135deg, #0d47a1, #1976d2);
            color: white;
            padding: 22px 35px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.18);
        }

        .header h1 {
            margin: 0;
            font-size: 28px;
        }

        .header p {
            margin: 8px 0 0;
            opacity: 0.95;
        }

        .top-links {
            margin-top: 12px;
            display: flex;
            gap: 10px;
            flex-wrap: wrap;
            align-items: center;
        }

        .top-links a, .admin-badge {
            color: white;
            background: rgba(255,255,255,0.18);
            padding: 8px 12px;
            border-radius: 999px;
            text-decoration: none;
            font-weight: bold;
            font-size: 13px;
        }

        .container {
            display: grid;
            grid-template-columns: 390px 1fr;
            gap: 22px;
            padding: 24px;
        }

        .card {
            background: white;
            border-radius: 16px;
            padding: 20px;
            box-shadow: 0 4px 14px rgba(15, 23, 42, 0.12);
        }

        .card h2 {
            margin-top: 0;
            color: #0d47a1;
            font-size: 20px;
        }

        label {
            font-weight: bold;
            display: block;
            margin-top: 13px;
            margin-bottom: 6px;
        }

        input, select, textarea {
            width: 100%;
            padding: 10px;
            border: 1px solid #bbdefb;
            border-radius: 10px;
            font-size: 14px;
            outline: none;
        }

        textarea {
            min-height: 85px;
            resize: vertical;
        }

        input:focus, select:focus, textarea:focus {
            border-color: #1976d2;
            box-shadow: 0 0 0 3px rgba(25, 118, 210, 0.15);
        }

        button, .btn {
            border: none;
            border-radius: 10px;
            padding: 10px 14px;
            font-weight: bold;
            cursor: pointer;
            text-decoration: none;
            display: inline-block;
            text-align: center;
            font-size: 14px;
        }

        .btn-primary {
            background: #1976d2;
            color: white;
        }

        .btn-primary:hover {
            background: #0d47a1;
        }

        .btn-green {
            background: #2e7d32;
            color: white;
        }

        .btn-green:hover {
            background: #1b5e20;
        }

        .btn-orange {
            background: #f57c00;
            color: white;
        }

        .btn-orange:hover {
            background: #e65100;
        }

        .btn-red {
            background: #d32f2f;
            color: white;
        }

        .btn-red:hover {
            background: #b71c1c;
        }

        .upload-btn {
            margin-top: 16px;
            width: 100%;
        }

        .filters {
            display: grid;
            grid-template-columns: 1.4fr 1fr 1fr 1fr 1fr auto;
            gap: 10px;
            align-items: end;
            margin-bottom: 18px;
        }

        .stats {
            margin-bottom: 15px;
            color: #0d47a1;
            font-weight: bold;
        }

        table {
            width: 100%;
            border-collapse: collapse;
            background: white;
            overflow: hidden;
            border-radius: 12px;
        }

        th {
            background: #0d47a1;
            color: white;
            padding: 11px;
            text-align: left;
            font-size: 14px;
        }

        td {
            padding: 10px;
            border-bottom: 1px solid #e3f2fd;
            font-size: 14px;
            vertical-align: top;
        }

        tr:hover {
            background: #f5f9ff;
        }

        .status {
            font-weight: bold;
            padding: 5px 9px;
            border-radius: 999px;
            display: inline-block;
            font-size: 13px;
        }

        .status-done {
            background: #e8f5e9;
            color: #2e7d32;
        }

        .status-watching {
            background: #fff3e0;
            color: #ef6c00;
        }

        .status-new {
            background: #ffebee;
            color: #c62828;
        }

        .folder-pill {
            background: #e3f2fd;
            color: #0d47a1;
            font-weight: bold;
            padding: 5px 9px;
            border-radius: 999px;
            display: inline-block;
            font-size: 13px;
        }

        .source-pill {
            background: #f3e8ff;
            color: #6b21a8;
            font-weight: bold;
            padding: 4px 8px;
            border-radius: 999px;
            display: inline-block;
            font-size: 12px;
            margin-top: 6px;
        }

        .actions {
            display: flex;
            gap: 6px;
            flex-wrap: wrap;
        }

        .empty {
            padding: 35px;
            text-align: center;
            color: #64748b;
            background: #f8fbff;
            border-radius: 12px;
        }

        .small-text {
            color: #64748b;
            font-size: 13px;
            line-height: 1.45;
        }

        .hint-box {
            margin-top: 14px;
            padding: 12px;
            border-radius: 12px;
            background: #e3f2fd;
            color: #0d47a1;
            font-size: 13px;
            line-height: 1.5;
        }

        .warning-box {
            margin-top: 14px;
            padding: 12px;
            border-radius: 12px;
            background: #fff7ed;
            color: #9a3412;
            font-size: 13px;
            line-height: 1.5;
        }

        .divider {
            margin: 18px 0 8px;
            height: 1px;
            background: #dbeafe;
        }

        @media (max-width: 1150px) {
            .container {
                grid-template-columns: 1fr;
            }

            .filters {
                grid-template-columns: 1fr;
            }
        }
    </style>
</head>

<body>
    <div class="header">
        <h1>🎬 Kho lưu trữ video cá nhân</h1>
        <p>Mọi người trong cùng Wi-Fi có thể thêm video, xem phim và tìm kiếm theo thư mục/bộ phim.</p>

        <div class="top-links">
            <span class="admin-badge">Địa chỉ LAN: http://{{ lan_ip }}:5000</span>

            {% if is_admin %}
                <span class="admin-badge">Đang đăng nhập quản trị</span>
                <a href="/logout">Đăng xuất</a>
            {% else %}
                <a href="/login">Đăng nhập quản trị để sửa/xóa</a>
            {% endif %}
        </div>
    </div>

    <div class="container">
        <div class="card">
            <h2>➕ Thêm video mới</h2>

            <form method="POST" action="/upload" enctype="multipart/form-data">
                <label>Tên video</label>
                <input
                    type="text"
                    name="title"
                    required
                    placeholder="Ví dụ: Tập 1, Trailer, Phim Doraemon..."
                >

                <label>Thư mục/Bộ phim lưu trữ</label>
                <input
                    type="text"
                    name="collection"
                    list="collection-list"
                    required
                    placeholder="Ví dụ: Mê đắm hương hoa, Doraemon..."
                >

                <datalist id="collection-list">
                    {% for c in collections %}
                        <option value="{{ c }}"></option>
                    {% endfor %}
                </datalist>

                <label>Chủ đề</label>
                <input
                    type="text"
                    name="topic"
                    list="topic-list"
                    required
                    placeholder="Ví dụ: Phim, Học tập, Gia đình..."
                >

                <datalist id="topic-list">
                    {% for t in topics %}
                        <option value="{{ t }}"></option>
                    {% endfor %}
                </datalist>

                <label>Thể loại</label>
                <input
                    type="text"
                    name="genre"
                    list="genre-list"
                    placeholder="Ví dụ: Tình cảm, hành động, bài giảng..."
                >

                <datalist id="genre-list">
                    {% for g in genres %}
                        <option value="{{ g }}"></option>
                    {% endfor %}
                </datalist>

                <label>Trạng thái</label>
                <select name="status">
                    <option>Chưa xem</option>
                    <option>Đang xem</option>
                    <option>Đã xem</option>
                </select>

                <label>Ghi chú</label>
                <textarea name="note" placeholder="Ghi chú thêm về video..."></textarea>

                <div class="divider"></div>

                <label>Chọn file video từ máy tính</label>
                <input type="file" name="video_file" accept="video/*">

                <label>Hoặc dán link video</label>
                <input
                    type="url"
                    name="video_url"
                    placeholder="Ví dụ: https://.../video.mp4 hoặc link video được phép tải"
                >

                <button class="btn btn-primary upload-btn" type="submit">
                    📤 Lưu video vào thư mục đã chọn
                </button>
            </form>

            <div class="hint-box">
                <b>Cách dùng:</b><br>
                Ai vào web cũng có thể thêm video. Video sẽ được lưu vào thư mục/bộ phim đã chọn.
            </div>

            <div class="warning-box">
                <b>Lưu ý:</b><br>
                Chỉ dùng chức năng tải link với video được phép tải/lưu. Một số web có thể chặn tải hoặc yêu cầu đăng nhập.
            </div>
        </div>

        <div class="card">
            <h2>📚 Danh sách video</h2>

            <form class="filters" method="GET" action="/">
                <div>
                    <label>Tìm kiếm</label>
                    <input
                        type="text"
                        name="q"
                        value="{{ q }}"
                        placeholder="Tìm theo tên, thư mục, chủ đề, thể loại..."
                    >
                </div>

                <div>
                    <label>Thư mục/Bộ phim</label>
                    <select name="collection">
                        <option value="">Tất cả thư mục</option>
                        {% for c in collections %}
                            <option value="{{ c }}" {% if collection_filter == c %}selected{% endif %}>
                                {{ c }}
                            </option>
                        {% endfor %}
                    </select>
                </div>

                <div>
                    <label>Chủ đề</label>
                    <select name="topic">
                        <option value="">Tất cả chủ đề</option>
                        {% for t in topics %}
                            <option value="{{ t }}" {% if topic_filter == t %}selected{% endif %}>
                                {{ t }}
                            </option>
                        {% endfor %}
                    </select>
                </div>

                <div>
                    <label>Thể loại</label>
                    <select name="genre">
                        <option value="">Tất cả thể loại</option>
                        {% for g in genres %}
                            <option value="{{ g }}" {% if genre_filter == g %}selected{% endif %}>
                                {{ g }}
                            </option>
                        {% endfor %}
                    </select>
                </div>

                <div>
                    <label>Trạng thái</label>
                    <select name="status">
                        <option value="">Tất cả trạng thái</option>
                        <option value="Chưa xem" {% if status_filter == "Chưa xem" %}selected{% endif %}>
                            Chưa xem
                        </option>
                        <option value="Đang xem" {% if status_filter == "Đang xem" %}selected{% endif %}>
                            Đang xem
                        </option>
                        <option value="Đã xem" {% if status_filter == "Đã xem" %}selected{% endif %}>
                            Đã xem
                        </option>
                    </select>
                </div>

                <button class="btn btn-green" type="submit">🔍 Lọc</button>
            </form>

            <div class="stats">
                Tổng video: {{ total }} | Đang hiển thị: {{ videos|length }}
            </div>

            {% if videos %}
                <table>
                    <thead>
                        <tr>
                            <th>ID</th>
                            <th>Tên video</th>
                            <th>Thư mục/Bộ phim</th>
                            <th>Chủ đề</th>
                            <th>Thể loại</th>
                            <th>Trạng thái</th>
                            <th>Ngày thêm</th>
                            <th>Thao tác</th>
                        </tr>
                    </thead>

                    <tbody>
                        {% for video in videos %}
                            <tr>
                                <td>{{ video["id"] }}</td>
                                <td>
                                    <b>{{ video["title"] }}</b><br>
                                    <span class="small-text">{{ video["note"] }}</span><br>

                                    {% if video["source_type"] == "link" %}
                                        <span class="source-pill">Tải từ link</span>
                                    {% else %}
                                        <span class="source-pill">Upload từ máy</span>
                                    {% endif %}
                                </td>
                                <td>
                                    <span class="folder-pill">
                                        {{ video["collection"] or "Chưa phân loại" }}
                                    </span>
                                </td>
                                <td>{{ video["topic"] }}</td>
                                <td>{{ video["genre"] }}</td>
                                <td>
                                    {% if video["status"] == "Đã xem" %}
                                        <span class="status status-done">Đã xem</span>
                                    {% elif video["status"] == "Đang xem" %}
                                        <span class="status status-watching">Đang xem</span>
                                    {% else %}
                                        <span class="status status-new">Chưa xem</span>
                                    {% endif %}
                                </td>
                                <td>{{ video["created_at"] }}</td>
                                <td>
                                    <div class="actions">
                                        <a class="btn btn-green" href="/watch/{{ video['id'] }}">▶ Xem</a>

                                        {% if is_admin %}
                                            <a class="btn btn-orange" href="/edit/{{ video['id'] }}">✏ Sửa</a>

                                            <form
                                                method="POST"
                                                action="/delete/{{ video['id'] }}"
                                                onsubmit="return confirm('Xóa video này khỏi web? File trong video_storage cũng sẽ bị xóa.');"
                                            >
                                                <button class="btn btn-red" type="submit">🗑 Xóa</button>
                                            </form>
                                        {% endif %}
                                    </div>
                                </td>
                            </tr>
                        {% endfor %}
                    </tbody>
                </table>
            {% else %}
                <div class="empty">
                    Chưa có video nào hoặc không tìm thấy kết quả phù hợp.
                </div>
            {% endif %}
        </div>
    </div>
</body>
</html>
"""


# ============================================================
# HTML XEM VIDEO
# ============================================================

WATCH_HTML = """
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <title>{{ video["title"] }}</title>

    <style>
        * {
            box-sizing: border-box;
            font-family: Arial, sans-serif;
        }

        body {
            margin: 0;
            background: #0f172a;
            color: white;
        }

        .container {
            max-width: 1100px;
            margin: auto;
            padding: 28px;
        }

        .top {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 14px;
            margin-bottom: 20px;
        }

        h1 {
            margin: 0;
            font-size: 28px;
        }

        .btn {
            background: #1976d2;
            color: white;
            padding: 10px 14px;
            border-radius: 10px;
            text-decoration: none;
            font-weight: bold;
        }

        .video-box {
            background: black;
            border-radius: 18px;
            overflow: hidden;
            box-shadow: 0 6px 18px rgba(0,0,0,0.4);
        }

        video {
            width: 100%;
            max-height: 72vh;
            display: block;
        }

        .info {
            margin-top: 18px;
            background: #1e293b;
            padding: 18px;
            border-radius: 14px;
            line-height: 1.6;
        }

        .info b {
            color: #93c5fd;
        }

        .note {
            color: #cbd5e1;
        }

        .source-url {
            color: #bfdbfe;
            word-break: break-all;
        }
    </style>
</head>

<body>
    <div class="container">
        <div class="top">
            <h1>▶ {{ video["title"] }}</h1>
            <a class="btn" href="/">← Quay lại thư viện</a>
        </div>

        <div class="video-box">
            <video controls autoplay>
                <source src="/video-file/{{ video['filename'] }}">
                Trình duyệt của em không hỗ trợ phát video này.
            </video>
        </div>

        <div class="info">
            <p><b>Thư mục/Bộ phim:</b> {{ video["collection"] or "Chưa phân loại" }}</p>
            <p><b>Chủ đề:</b> {{ video["topic"] }}</p>
            <p><b>Thể loại:</b> {{ video["genre"] }}</p>
            <p><b>Trạng thái:</b> {{ video["status"] }}</p>
            <p><b>Nguồn:</b> {{ "Tải từ link" if video["source_type"] == "link" else "Upload từ máy" }}</p>
            {% if video["source_url"] %}
                <p><b>Link gốc:</b> <span class="source-url">{{ video["source_url"] }}</span></p>
            {% endif %}
            <p><b>Ngày thêm:</b> {{ video["created_at"] }}</p>
            <p class="note"><b>Ghi chú:</b> {{ video["note"] }}</p>
        </div>
    </div>
</body>
</html>
"""


# ============================================================
# HTML ĐĂNG NHẬP QUẢN TRỊ
# ============================================================

LOGIN_HTML = """
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <title>Đăng nhập quản trị</title>

    <style>
        * {
            box-sizing: border-box;
            font-family: Arial, sans-serif;
        }

        body {
            margin: 0;
            background: #eef5ff;
            color: #1f2937;
        }

        .box {
            max-width: 430px;
            margin: 80px auto;
            background: white;
            padding: 26px;
            border-radius: 18px;
            box-shadow: 0 4px 14px rgba(15, 23, 42, 0.14);
        }

        h1 {
            color: #0d47a1;
            margin-top: 0;
        }

        label {
            display: block;
            font-weight: bold;
            margin-top: 14px;
            margin-bottom: 6px;
        }

        input {
            width: 100%;
            padding: 11px;
            border-radius: 10px;
            border: 1px solid #bbdefb;
            font-size: 14px;
        }

        .btn {
            margin-top: 18px;
            width: 100%;
            border: none;
            border-radius: 10px;
            padding: 11px;
            background: #1976d2;
            color: white;
            font-weight: bold;
            cursor: pointer;
        }

        .back {
            display: block;
            margin-top: 14px;
            color: #1976d2;
            text-decoration: none;
            font-weight: bold;
        }

        .error {
            background: #ffebee;
            color: #b71c1c;
            padding: 10px;
            border-radius: 10px;
            margin-bottom: 12px;
        }
    </style>
</head>

<body>
    <div class="box">
        <h1>🔐 Đăng nhập quản trị</h1>

        {% if error %}
            <div class="error">{{ error }}</div>
        {% endif %}

        <form method="POST" action="/login">
            <label>Mật khẩu quản trị</label>
            <input type="password" name="password" required placeholder="Nhập mật khẩu...">

            <button class="btn" type="submit">Đăng nhập</button>
        </form>

        <a class="back" href="/">← Quay lại thư viện</a>
    </div>
</body>
</html>
"""


# ============================================================
# HTML SỬA VIDEO
# ============================================================

EDIT_HTML = """
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <title>Sửa video</title>

    <style>
        * {
            box-sizing: border-box;
            font-family: Arial, sans-serif;
        }

        body {
            background: #eef5ff;
            margin: 0;
            color: #1f2937;
        }

        .container {
            max-width: 720px;
            margin: 35px auto;
            background: white;
            border-radius: 18px;
            padding: 24px;
            box-shadow: 0 4px 14px rgba(15, 23, 42, 0.12);
        }

        h1 {
            color: #0d47a1;
            margin-top: 0;
        }

        label {
            display: block;
            font-weight: bold;
            margin-top: 14px;
            margin-bottom: 6px;
        }

        input, select, textarea {
            width: 100%;
            padding: 10px;
            border: 1px solid #bbdefb;
            border-radius: 10px;
            font-size: 14px;
            outline: none;
        }

        textarea {
            min-height: 90px;
            resize: vertical;
        }

        .actions {
            display: flex;
            gap: 10px;
            margin-top: 18px;
        }

        .btn {
            border: none;
            border-radius: 10px;
            padding: 11px 15px;
            font-weight: bold;
            cursor: pointer;
            text-decoration: none;
            display: inline-block;
        }

        .btn-primary {
            background: #1976d2;
            color: white;
        }

        .btn-gray {
            background: #64748b;
            color: white;
        }

        .hint {
            margin-top: 14px;
            color: #64748b;
            font-size: 13px;
            line-height: 1.5;
        }
    </style>
</head>

<body>
    <div class="container">
        <h1>✏ Sửa thông tin video</h1>

        <form method="POST" action="/edit/{{ video['id'] }}">
            <label>Tên video</label>
            <input type="text" name="title" value="{{ video['title'] }}" required>

            <label>Thư mục/Bộ phim lưu trữ</label>
            <input
                type="text"
                name="collection"
                list="collection-list"
                value="{{ video['collection'] or 'Chưa phân loại' }}"
                required
            >

            <datalist id="collection-list">
                {% for c in collections %}
                    <option value="{{ c }}"></option>
                {% endfor %}
            </datalist>

            <label>Chủ đề</label>
            <input
                type="text"
                name="topic"
                list="topic-list"
                value="{{ video['topic'] }}"
                required
            >

            <datalist id="topic-list">
                {% for t in topics %}
                    <option value="{{ t }}"></option>
                {% endfor %}
            </datalist>

            <label>Thể loại</label>
            <input
                type="text"
                name="genre"
                list="genre-list"
                value="{{ video['genre'] }}"
            >

            <datalist id="genre-list">
                {% for g in genres %}
                    <option value="{{ g }}"></option>
                {% endfor %}
            </datalist>

            <label>Trạng thái</label>
            <select name="status">
                <option value="Chưa xem" {% if video["status"] == "Chưa xem" %}selected{% endif %}>
                    Chưa xem
                </option>
                <option value="Đang xem" {% if video["status"] == "Đang xem" %}selected{% endif %}>
                    Đang xem
                </option>
                <option value="Đã xem" {% if video["status"] == "Đã xem" %}selected{% endif %}>
                    Đã xem
                </option>
            </select>

            <label>Ghi chú</label>
            <textarea name="note">{{ video['note'] }}</textarea>

            <p class="hint">
                Nếu đổi thư mục/bộ phim, file video sẽ được chuyển sang thư mục mới trong <b>video_storage</b>.
            </p>

            <div class="actions">
                <button class="btn btn-primary" type="submit">💾 Lưu thay đổi</button>
                <a class="btn btn-gray" href="/">Hủy</a>
            </div>
        </form>
    </div>
</body>
</html>
"""


# ============================================================
# ROUTES
# ============================================================

@app.route("/healthz")
def healthz():
    return "OK", 200


@app.route("/")
def index():
    q = request.args.get("q", "").strip()
    collection_filter = request.args.get("collection", "").strip()
    topic_filter = request.args.get("topic", "").strip()
    genre_filter = request.args.get("genre", "").strip()
    status_filter = request.args.get("status", "").strip()

    conn = ket_noi_db()

    query = "SELECT * FROM videos WHERE 1=1"
    params = []

    if q:
        query += """
            AND (
                title LIKE ?
                OR collection LIKE ?
                OR topic LIKE ?
                OR genre LIKE ?
                OR status LIKE ?
                OR note LIKE ?
                OR source_url LIKE ?
            )
        """
        keyword = f"%{q}%"
        params.extend([keyword, keyword, keyword, keyword, keyword, keyword, keyword])

    if collection_filter:
        query += " AND collection = ?"
        params.append(collection_filter)

    if topic_filter:
        query += " AND topic = ?"
        params.append(topic_filter)

    if genre_filter:
        query += " AND genre = ?"
        params.append(genre_filter)

    if status_filter:
        query += " AND status = ?"
        params.append(status_filter)

    query += " ORDER BY collection ASC, id DESC"

    videos = conn.execute(query, params).fetchall()
    total = conn.execute("SELECT COUNT(*) AS total FROM videos").fetchone()["total"]

    conn.close()

    return render_template_string(
        INDEX_HTML,
        videos=videos,
        topics=lay_danh_sach_chu_de(),
        genres=lay_danh_sach_the_loai(),
        collections=lay_danh_sach_thu_muc_phim(),
        q=q,
        collection_filter=collection_filter,
        topic_filter=topic_filter,
        genre_filter=genre_filter,
        status_filter=status_filter,
        total=total,
        is_admin=da_dang_nhap_admin(),
        lan_ip=lay_ip_lan()
    )


@app.route("/upload", methods=["POST"])
def upload():
    title = request.form.get("title", "").strip()
    collection = request.form.get("collection", "").strip()
    topic = request.form.get("topic", "").strip()
    genre = request.form.get("genre", "").strip()
    status = request.form.get("status", "Chưa xem").strip()
    note = request.form.get("note", "").strip()
    video_url = request.form.get("video_url", "").strip()

    file = request.files.get("video_file")

    if not title:
        return "Thiếu tên video.", 400

    if not collection:
        return "Thiếu thư mục/bộ phim lưu trữ.", 400

    if not topic:
        return "Thiếu chủ đề.", 400

    co_file = file and file.filename != ""
    co_link = video_url != ""

    if not co_file and not co_link:
        return "Em cần chọn file video hoặc dán link video.", 400

    folder_name, _ = tao_thu_muc_bo_phim(collection)

    try:
        if co_file:
            filename_luu_db, original_name = luu_file_upload(file, folder_name)
            source_type = "upload"
            source_url = ""
        else:
            filename_luu_db, original_name = tai_video_tu_link(video_url, folder_name)
            source_type = "link"
            source_url = video_url

    except Exception as e:
        return f"Không thể lưu video: {e}", 400

    created_at = datetime.now().strftime("%d/%m/%Y %H:%M")

    conn = ket_noi_db()
    conn.execute("""
        INSERT INTO videos (
            title, collection, folder_name, topic, genre, status, note,
            filename, original_name, source_type, source_url, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        title, collection, folder_name, topic, genre, status, note,
        filename_luu_db, original_name, source_type, source_url, created_at
    ))
    conn.commit()
    conn.close()

    return redirect(url_for("index"))


@app.route("/watch/<int:video_id>")
def watch(video_id):
    video = lay_video_theo_id(video_id)

    if not video:
        abort(404)

    video_path = tao_duong_dan_video_an_toan(video["filename"])

    if not os.path.exists(video_path):
        return "File video không còn tồn tại trong thư mục video_storage.", 404

    return render_template_string(WATCH_HTML, video=video)


@app.route("/video-file/<path:filename>")
def video_file(filename):
    return send_from_directory(VIDEO_FOLDER, filename)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = ""

    if request.method == "POST":
        password = request.form.get("password", "")

        if password == ADMIN_PASSWORD:
            session["admin"] = True
            return redirect(url_for("index"))

        error = "Sai mật khẩu quản trị."

    return render_template_string(LOGIN_HTML, error=error)


@app.route("/logout")
def logout():
    session.pop("admin", None)
    return redirect(url_for("index"))


@app.route("/edit/<int:video_id>", methods=["GET", "POST"])
def edit(video_id):
    if not da_dang_nhap_admin():
        return redirect(url_for("login"))

    video = lay_video_theo_id(video_id)

    if not video:
        abort(404)

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        collection = request.form.get("collection", "").strip()
        topic = request.form.get("topic", "").strip()
        genre = request.form.get("genre", "").strip()
        status = request.form.get("status", "Chưa xem").strip()
        note = request.form.get("note", "").strip()

        if not title:
            return "Thiếu tên video.", 400

        if not collection:
            return "Thiếu thư mục/bộ phim lưu trữ.", 400

        if not topic:
            return "Thiếu chủ đề.", 400

        filename_moi, folder_name_moi = di_chuyen_video_sang_thu_muc_moi(video, collection)

        conn = ket_noi_db()
        conn.execute("""
            UPDATE videos
            SET title = ?, collection = ?, folder_name = ?, topic = ?, genre = ?, status = ?, note = ?, filename = ?
            WHERE id = ?
        """, (
            title, collection, folder_name_moi, topic, genre, status, note, filename_moi, video_id
        ))
        conn.commit()
        conn.close()

        return redirect(url_for("index"))

    return render_template_string(
        EDIT_HTML,
        video=video,
        topics=lay_danh_sach_chu_de(),
        genres=lay_danh_sach_the_loai(),
        collections=lay_danh_sach_thu_muc_phim()
    )


@app.route("/delete/<int:video_id>", methods=["POST"])
def delete(video_id):
    if not da_dang_nhap_admin():
        return redirect(url_for("login"))

    video = lay_video_theo_id(video_id)

    if not video:
        abort(404)

    video_path = tao_duong_dan_video_an_toan(video["filename"])

    if os.path.exists(video_path):
        os.remove(video_path)
        xoa_thu_muc_neu_rong(video_path)

    conn = ket_noi_db()
    conn.execute("DELETE FROM videos WHERE id = ?", (video_id,))
    conn.commit()
    conn.close()

    return redirect(url_for("index"))


# ============================================================
# KHỞI TẠO DỮ LIỆU
# ============================================================

# Dòng này giúp app tự khởi tạo database/thư mục khi chạy bằng hosting như Gunicorn.
# Nhờ vậy khi deploy online, em không cần mở VS Code để bấm Run nữa.
tao_thu_muc_luu_video()
khoi_tao_db()


# ============================================================
# CHẠY WEB LOCAL
# ============================================================

if __name__ == "__main__":
    ip = lay_ip_lan()
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"

    print()
    print("==============================================")
    print("  KHO LƯU TRỮ VIDEO ĐANG CHẠY")
    print("==============================================")
    print("  Mở trên máy em:")
    print(f"  http://127.0.0.1:{port}")
    print()
    print("  Người khác cùng Wi-Fi mở:")
    print(f"  http://{ip}:{port}")
    print()
    print("  Khi deploy online, web sẽ có link riêng của hosting.")
    print("==============================================")
    print()

    app.run(host="0.0.0.0", port=port, debug=debug)
