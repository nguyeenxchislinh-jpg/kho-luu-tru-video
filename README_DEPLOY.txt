HUONG DAN DUA WEB KHO VIDEO LEN INTERNET

1) Chuan bi
- Day 4 file nay len GitHub: app.py, requirements.txt, Procfile, .gitignore
- Khong day file thu_vien_video.db va thu muc video_storage len GitHub.

2) Deploy len Render
- Vao Render Dashboard -> New -> Web Service -> Connect repo GitHub.
- Build Command: pip install -r requirements.txt
- Start Command: gunicorn app:app --timeout 300
- Environment Variables:
  ADMIN_PASSWORD = mat_khau_quan_tri_cua_em
  SECRET_KEY = mot_chuoi_bi_mat_dai_bat_ky
  DATA_DIR = /var/data
  MAX_VIDEO_BYTES = 2147483648

3) Luu video/database lau dai
- Phai them Persistent Disk tren hosting, mount path: /var/data
- Neu khong co disk luu tru ben vung, video va database co the mat khi server restart/redeploy.

4) Sau khi deploy
- Render se tao link dang: https://ten-web.onrender.com
- Tu luc do em va nguoi khac co the vao bat ky dau, khong can mo VS Code va khong can chay python app.py tren may em nua.

Luu y: Video thuong nang, neu dung mien phi co the bi gioi han dung luong/bang thong. De dung that on dinh, nen dung hosting/VPS co o luu tru rieng.
