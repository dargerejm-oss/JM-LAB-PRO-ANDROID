# -*- coding: utf-8 -*-
"""
PHOTO MOVE PRO — par JM.DARGERE
Range tes photos dans des dossiers (année / mois / jour / lieu / appareil) et les renomme,
le tout en cases à cocher. 15 langues. Outil original (pas une copie d'un autre logiciel).

  Copier  : les originaux ne bougent pas.
  Déplacer: l'original n'est effacé qu'après vérification complète de la copie (empreinte SHA-1).
"""
import os
import re
import sys
import csv
import json
import time
import queue
import shutil
import struct
import hashlib
import threading
import concurrent.futures
import webbrowser
import subprocess
import urllib.request
import urllib.parse
from datetime import datetime

try:
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
except Exception:          # permet de tester le moteur sans écran
    tk = None

try:
    import winsound
except Exception:
    winsound = None

if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

APP_NAME = "PHOTO MOVE PRO"
INSTAGRAM = "https://www.instagram.com/jean_michel_dargere/"
TEL = "+33 6 13 37 10 42"
MAIL = "dargerejm@gmail.com"
REGLAGES = os.path.join(os.path.expanduser("~"), ".photo_move_pro.json")
LIEUX_CACHE = os.path.join(os.path.expanduser("~"), ".photo_move_pro_lieux.json")

EXT_RAW = {".raf", ".dng", ".nef", ".cr2", ".cr3", ".arw", ".orf", ".rw2"}
EXT_IMG = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".webp"}
EXT_PHOTOS = EXT_IMG | EXT_RAW
EXT_SIDE = (".xmp", ".aae", ".thm")
EXT_VIDEOS = {".mp4", ".mov", ".avi", ".mkv", ".mts", ".m2ts", ".3gp"}

# ------------------------------------------------------------------ LANGUES
LANGS = [("fr", "Français"), ("en", "English"), ("es", "Español"), ("pt", "Português"),
         ("de", "Deutsch"), ("it", "Italiano"), ("th", "ไทย"), ("hi", "हिन्दी"), ("zh", "中文"),
         ("ar", "العربية"), ("id", "Bahasa Indonesia"), ("ja", "日本語"), ("ko", "한국어"),
         ("tr", "Türkçe"), ("vi", "Tiếng Việt")]
CODES = [c for c, _n in LANGS]

_ROWS = r'''Photos§Photos§Fotos§Fotos§Fotos§Foto§รูปภาพ§फ़ोटो§照片§الصور§Foto§写真§사진§Fotoğraflar§Ảnh
Dossiers§Folders§Carpetas§Pastas§Ordner§Cartelle§โฟลเดอร์§फ़ोल्डर§文件夹§المجلدات§Folder§フォルダ§폴더§Klasörler§Thư mục
Noms§Names§Nombres§Nomes§Namen§Nomi§ชื่อไฟล์§नाम§文件名§الأسماء§Nama§名前§이름§Adlar§Tên tệp
Lancer§Start§Iniciar§Iniciar§Starten§Avvia§เริ่ม§शुरू§开始§ابدأ§Mulai§開始§시작§Başlat§Bắt đầu
Dossier des photos à ranger§Folder of photos to organize§Carpeta de fotos para ordenar§Pasta das fotos a organizar§Ordner der zu sortierenden Fotos§Cartella delle foto da ordinare§โฟลเดอร์รูปที่จะจัดเรียง§व्यवस्थित करने वाली फ़ोटो का फ़ोल्डर§要整理的照片文件夹§مجلد الصور المراد ترتيبها§Folder foto yang akan dirapikan§整理する写真のフォルダ§정리할 사진 폴더§Düzenlenecek fotoğrafların klasörü§Thư mục ảnh cần sắp xếp
Dossier d'arrivée§Destination folder§Carpeta de destino§Pasta de destino§Zielordner§Cartella di destinazione§โฟลเดอร์ปลายทาง§गंतव्य फ़ोल्डर§目标文件夹§مجلد الوجهة§Folder tujuan§保存先フォルダ§대상 폴더§Hedef klasör§Thư mục đích
Choisir…§Browse…§Elegir…§Escolher…§Auswählen…§Scegli…§เลือก…§चुनें…§选择…§اختيار…§Pilih…§選択…§선택…§Seç…§Chọn…
Inclure les sous-dossiers§Include subfolders§Incluir subcarpetas§Incluir subpastas§Unterordner einbeziehen§Includi le sottocartelle§รวมโฟลเดอร์ย่อย§उप-फ़ोल्डर शामिल करें§包含子文件夹§تضمين المجلدات الفرعية§Sertakan subfolder§サブフォルダを含める§하위 폴더 포함§Alt klasörleri dahil et§Bao gồm thư mục con
Copier : les originaux restent en place§Copy: originals stay where they are§Copiar: los originales se quedan donde están§Copiar: os originais ficam no lugar§Kopieren: die Originale bleiben liegen§Copia: gli originali restano al loro posto§คัดลอก: ต้นฉบับยังอยู่ที่เดิม§कॉपी: मूल फ़ाइलें अपनी जगह रहती हैं§复制：原文件保持不动§نسخ: تبقى الأصول في مكانها§Salin: file asli tetap di tempatnya§コピー：元のファイルはそのまま残ります§복사: 원본은 그대로 둡니다§Kopyala: orijinaller yerinde kalır§Sao chép: bản gốc được giữ nguyên
Déplacer : l'original n'est effacé qu'après vérification§Move: the original is deleted only after verification§Mover: el original solo se borra tras verificar§Mover: o original só é apagado após a verificação§Verschieben: das Original wird erst nach Prüfung gelöscht§Sposta: l'originale viene eliminato solo dopo la verifica§ย้าย: ลบต้นฉบับหลังตรวจสอบแล้วเท่านั้น§स्थानांतरित: जाँच के बाद ही मूल फ़ाइल हटती है§移动：验证后才删除原文件§نقل: لا يُحذف الأصل إلا بعد التحقق§Pindahkan: file asli dihapus hanya setelah diverifikasi§移動：確認後にのみ元のファイルを削除します§이동: 확인 후에만 원본을 삭제합니다§Taşı: orijinal yalnızca doğrulamadan sonra silinir§Di chuyển: bản gốc chỉ bị xóa sau khi kiểm tra
Aussi les vidéos§Videos too§También los vídeos§Também os vídeos§Auch Videos§Anche i video§รวมวิดีโอด้วย§वीडियो भी§也包含视频§الفيديوهات أيضًا§Video juga§動画も含める§동영상도 포함§Videolar da§Cả video
Sans date de prise de vue, chercher la date dans le nom du fichier§If there is no shooting date, look for the date in the file name§Sin fecha de captura, buscar la fecha en el nombre del archivo§Sem data de captura, procurar a data no nome do arquivo§Ohne Aufnahmedatum das Datum im Dateinamen suchen§Senza data di scatto, cerca la data nel nome del file§หากไม่มีวันที่ถ่าย ให้หาวันที่จากชื่อไฟล์§यदि खींचने की तारीख़ न हो, तो फ़ाइल के नाम में तारीख़ खोजें§没有拍摄日期时，从文件名中查找日期§إذا لم يوجد تاريخ التقاط، ابحث عن التاريخ في اسم الملف§Jika tidak ada tanggal pengambilan, cari tanggal di nama file§撮影日がない場合は、ファイル名から日付を探す§촬영 날짜가 없으면 파일 이름에서 날짜 찾기§Çekim tarihi yoksa dosya adında tarihi ara§Nếu không có ngày chụp, tìm ngày trong tên tệp
Ranger dans des dossiers§Sort into folders§Ordenar en carpetas§Organizar em pastas§In Ordner einsortieren§Ordina in cartelle§จัดเข้าโฟลเดอร์§फ़ोल्डरों में रखें§按文件夹整理§الترتيب في مجلدات§Rapikan ke dalam folder§フォルダに整理する§폴더로 정리§Klasörlere ayır§Sắp xếp vào thư mục
Un dossier par niveau§One folder per level§Una carpeta por nivel§Uma pasta por nível§Ein Ordner pro Ebene§Una cartella per livello§หนึ่งโฟลเดอร์ต่อหนึ่งระดับ§प्रत्येक स्तर के लिए एक फ़ोल्डर§每级一个文件夹§مجلد لكل مستوى§Satu folder per tingkat§階層ごとにフォルダを作る§단계마다 폴더 하나§Her düzey için bir klasör§Mỗi cấp một thư mục
Un seul dossier§A single folder§Una sola carpeta§Uma única pasta§Ein einziger Ordner§Una sola cartella§โฟลเดอร์เดียว§केवल एक फ़ोल्डर§单个文件夹§مجلد واحد§Satu folder saja§1つのフォルダにまとめる§폴더 하나§Tek klasör§Một thư mục duy nhất
Année§Year§Año§Ano§Jahr§Anno§ปี§वर्ष§年§السنة§Tahun§年§연도§Yıl§Năm
Mois§Month§Mes§Mês§Monat§Mese§เดือน§महीना§月§الشهر§Bulan§月§월§Ay§Tháng
Jour§Day§Día§Dia§Tag§Giorno§วัน§दिन§日§اليوم§Hari§日§일§Gün§Ngày
Lieu (GPS)§Place (GPS)§Lugar (GPS)§Local (GPS)§Ort (GPS)§Luogo (GPS)§สถานที่ (GPS)§स्थान (GPS)§地点 (GPS)§المكان (GPS)§Lokasi (GPS)§場所 (GPS)§장소 (GPS)§Yer (GPS)§Địa điểm (GPS)
Appareil photo§Camera§Cámara§Câmera§Kamera§Fotocamera§กล้อง§कैमरा§相机§الكاميرا§Kamera§カメラ§카메라§Kamera§Máy ảnh
Langue des noms de mois§Language of month names§Idioma de los nombres de mes§Idioma dos nomes dos meses§Sprache der Monatsnamen§Lingua dei nomi dei mesi§ภาษาของชื่อเดือน§महीनों के नामों की भाषा§月份名称的语言§لغة أسماء الأشهر§Bahasa nama bulan§月名の言語§월 이름 언어§Ay adlarının dili§Ngôn ngữ tên tháng
Exemple§Example§Ejemplo§Exemplo§Beispiel§Esempio§ตัวอย่าง§उदाहरण§示例§مثال§Contoh§例§예시§Örnek§Ví dụ
Renommer les fichiers§Rename the files§Renombrar los archivos§Renomear os arquivos§Dateien umbenennen§Rinomina i file§เปลี่ยนชื่อไฟล์§फ़ाइलों का नाम बदलें§重命名文件§إعادة تسمية الملفات§Ganti nama file§ファイル名を変更する§파일 이름 바꾸기§Dosyaları yeniden adlandır§Đổi tên tệp
Date§Date§Fecha§Data§Datum§Data§วันที่§तारीख़§日期§التاريخ§Tanggal§日付§날짜§Tarih§Ngày tháng
Heure§Time§Hora§Hora§Uhrzeit§Ora§เวลา§समय§时间§الوقت§Waktu§時刻§시간§Saat§Giờ
Coordonnées GPS§GPS coordinates§Coordenadas GPS§Coordenadas GPS§GPS-Koordinaten§Coordinate GPS§พิกัด GPS§GPS निर्देशांक§GPS 坐标§إحداثيات GPS§Koordinat GPS§GPS座標§GPS 좌표§GPS koordinatları§Tọa độ GPS
Nom d'origine§Original name§Nombre original§Nome original§Originalname§Nome originale§ชื่อเดิม§मूल नाम§原文件名§الاسم الأصلي§Nama asli§元の名前§원래 이름§Özgün ad§Tên gốc
Numéro (001, 002…)§Number (001, 002…)§Número (001, 002…)§Número (001, 002…)§Nummer (001, 002…)§Numero (001, 002…)§ลำดับ (001, 002…)§क्रमांक (001, 002…)§编号 (001, 002…)§الرقم (001, 002…)§Nomor (001, 002…)§番号 (001, 002…)§번호 (001, 002…)§Numara (001, 002…)§Số thứ tự (001, 002…)
Séparateur§Separator§Separador§Separador§Trennzeichen§Separatore§ตัวคั่น§विभाजक§分隔符§الفاصل§Pemisah§区切り文字§구분 기호§Ayırıcı§Dấu phân cách
aucun§none§ninguno§nenhum§keins§nessuno§ไม่มี§कोई नहीं§无§بدون§tidak ada§なし§없음§yok§không
Le rangement utilise la vraie date de la photo, quel que soit le nouveau nom.§Sorting uses the photo's real date, whatever the new name is.§El orden usa la fecha real de la foto, sea cual sea el nombre nuevo.§A organização usa a data real da foto, seja qual for o novo nome.§Das Einsortieren nutzt das echte Datum des Fotos, egal wie der neue Name lautet.§L'ordinamento usa la data reale della foto, qualunque sia il nuovo nome.§การจัดเรียงใช้วันที่จริงของรูป ไม่ว่าชื่อใหม่จะเป็นอย่างไร§छँटाई फ़ोटो की असली तारीख़ से होती है, नया नाम चाहे जो हो।§整理时使用照片的真实日期，与新文件名无关。§يعتمد الترتيب على التاريخ الحقيقي للصورة مهما كان الاسم الجديد.§Pengaturan memakai tanggal asli foto, apa pun nama barunya.§整理には、新しい名前に関係なく写真の本当の日付を使います。§정리는 새 이름과 상관없이 사진의 실제 날짜를 사용합니다.§Düzenleme, yeni ad ne olursa olsun fotoğrafın gerçek tarihini kullanır.§Việc sắp xếp dùng ngày thật của ảnh, bất kể tên mới là gì.
Extension en minuscules (.jpg)§Lowercase extension (.jpg)§Extensión en minúsculas (.jpg)§Extensão em minúsculas (.jpg)§Dateiendung kleingeschrieben (.jpg)§Estensione in minuscolo (.jpg)§นามสกุลเป็นตัวพิมพ์เล็ก (.jpg)§एक्सटेंशन छोटे अक्षरों में (.jpg)§扩展名小写 (.jpg)§الامتداد بأحرف صغيرة (.jpg)§Ekstensi huruf kecil (.jpg)§拡張子を小文字にする (.jpg)§확장자 소문자 (.jpg)§Uzantı küçük harfle (.jpg)§Đuôi tệp viết thường (.jpg)
Aperçu§Preview§Vista previa§Pré-visualização§Vorschau§Anteprima§ตัวอย่าง§पूर्वावलोकन§预览§معاينة§Pratinjau§プレビュー§미리보기§Önizleme§Xem trước
LANCER§START§INICIAR§INICIAR§STARTEN§AVVIA§เริ่ม§शुरू करें§开始§ابدأ§MULAI§開始§시작§BAŞLAT§BẮT ĐẦU
STOP§STOP§PARAR§PARAR§STOPP§STOP§หยุด§रोकें§停止§إيقاف§BERHENTI§停止§중지§DURDUR§DỪNG
Original§Original§Original§Original§Original§Originale§ต้นฉบับ§मूल§原文件§الأصل§Asli§元§원본§Orijinal§Bản gốc
Nouvel emplacement§New location§Nueva ubicación§Novo local§Neuer Ort§Nuova posizione§ตำแหน่งใหม่§नया स्थान§新位置§الموقع الجديد§Lokasi baru§新しい場所§새 위치§Yeni konum§Vị trí mới
TERMINÉ§FINISHED§TERMINADO§CONCLUÍDO§FERTIG§TERMINATO§เสร็จสิ้น§पूरा हुआ§已完成§انتهى§SELESAI§完了§완료§TAMAMLANDI§HOÀN TẤT
ARRÊTÉ§STOPPED§DETENIDO§PARADO§GESTOPPT§FERMATO§หยุดแล้ว§रुका हुआ§已停止§تم الإيقاف§DIHENTIKAN§停止しました§중지됨§DURDURULDU§ĐÃ DỪNG
Aucune photo trouvée.§No photos found.§No se encontró ninguna foto.§Nenhuma foto encontrada.§Keine Fotos gefunden.§Nessuna foto trovata.§ไม่พบรูปภาพ§कोई फ़ोटो नहीं मिली।§没有找到照片。§لم يتم العثور على صور.§Tidak ada foto ditemukan.§写真が見つかりません。§사진을 찾을 수 없습니다.§Fotoğraf bulunamadı.§Không tìm thấy ảnh.
Choisis d'abord le dossier des photos et le dossier d'arrivée.§First choose the photos folder and the destination folder.§Primero elige la carpeta de fotos y la carpeta de destino.§Primeiro escolha a pasta das fotos e a pasta de destino.§Wähle zuerst den Fotoordner und den Zielordner.§Scegli prima la cartella delle foto e quella di destinazione.§เลือกโฟลเดอร์รูปและโฟลเดอร์ปลายทางก่อน§पहले फ़ोटो का फ़ोल्डर और गंतव्य फ़ोल्डर चुनें।§请先选择照片文件夹和目标文件夹。§اختر أولًا مجلد الصور ومجلد الوجهة.§Pilih dulu folder foto dan folder tujuan.§先に写真のフォルダと保存先フォルダを選んでください。§먼저 사진 폴더와 대상 폴더를 선택하세요.§Önce fotoğraf klasörünü ve hedef klasörü seç.§Hãy chọn thư mục ảnh và thư mục đích trước.
Je vais DÉPLACER {0} fichiers. Chaque copie est vérifiée avant d'effacer l'original. Continuer ?§I am going to MOVE {0} files. Each copy is verified before the original is deleted. Continue?§Voy a MOVER {0} archivos. Cada copia se verifica antes de borrar el original. ¿Continuar?§Vou MOVER {0} arquivos. Cada cópia é verificada antes de apagar o original. Continuar?§Ich werde {0} Dateien VERSCHIEBEN. Jede Kopie wird geprüft, bevor das Original gelöscht wird. Fortfahren?§Sto per SPOSTARE {0} file. Ogni copia viene verificata prima di eliminare l'originale. Continuare?§จะย้ายไฟล์ {0} ไฟล์ ทุกสำเนาจะถูกตรวจสอบก่อนลบต้นฉบับ ดำเนินการต่อหรือไม่?§मैं {0} फ़ाइलें स्थानांतरित करने वाला हूँ। मूल फ़ाइल हटाने से पहले हर कॉपी की जाँच होती है। जारी रखें?§即将移动 {0} 个文件。删除原文件前会验证每个副本。继续吗？§سأنقل {0} ملفًا. يتم التحقق من كل نسخة قبل حذف الأصل. هل تتابع؟§Akan MEMINDAHKAN {0} file. Setiap salinan diverifikasi sebelum file asli dihapus. Lanjutkan?§{0} 個のファイルを移動します。元のファイルを削除する前に、各コピーを確認します。続行しますか？§파일 {0}개를 이동합니다. 원본을 삭제하기 전에 각 복사본을 확인합니다. 계속할까요?§{0} dosya TAŞINACAK. Orijinal silinmeden önce her kopya doğrulanır. Devam edilsin mi?§Sắp DI CHUYỂN {0} tệp. Mỗi bản sao được kiểm tra trước khi xóa bản gốc. Tiếp tục?
Je range {0} / {1}…§Organizing {0} / {1}…§Ordenando {0} / {1}…§Organizando {0} / {1}…§Sortiere {0} / {1}…§Ordino {0} / {1}…§กำลังจัดเรียง {0} / {1}…§व्यवस्थित कर रहा हूँ {0} / {1}…§正在整理 {0} / {1}…§جارٍ الترتيب {0} / {1}…§Merapikan {0} / {1}…§整理中 {0} / {1}…§정리하는 중 {0} / {1}…§Düzenleniyor {0} / {1}…§Đang sắp xếp {0} / {1}…
{0} rangés · {1} doublons ignorés · {2} erreurs§{0} organized · {1} duplicates skipped · {2} errors§{0} ordenados · {1} duplicados omitidos · {2} errores§{0} organizados · {1} duplicados ignorados · {2} erros§{0} sortiert · {1} Duplikate übersprungen · {2} Fehler§{0} ordinati · {1} duplicati ignorati · {2} errori§จัดเรียง {0} · ข้ามไฟล์ซ้ำ {1} · ข้อผิดพลาด {2}§{0} व्यवस्थित · {1} डुप्लिकेट छोड़े · {2} त्रुटियाँ§已整理 {0} · 跳过重复 {1} · 错误 {2}§تم ترتيب {0} · تخطي {1} مكرر · {2} أخطاء§{0} dirapikan · {1} duplikat dilewati · {2} kesalahan§{0} 件を整理 · 重複 {1} 件をスキップ · エラー {2} 件§{0}개 정리 · 중복 {1}개 건너뜀 · 오류 {2}개§{0} düzenlendi · {1} kopya atlandı · {2} hata§Đã sắp xếp {0} · bỏ qua {1} trùng · {2} lỗi
Je cherche les lieux (internet)…§Looking up places (internet)…§Buscando los lugares (internet)…§Procurando os locais (internet)…§Suche die Orte (Internet)…§Cerco i luoghi (internet)…§กำลังค้นหาสถานที่ (อินเทอร์เน็ต)…§स्थान खोज रहा हूँ (इंटरनेट)…§正在查询地点（联网）…§أبحث عن الأماكن (الإنترنت)…§Mencari lokasi (internet)…§場所を検索中（インターネット）…§장소를 찾는 중(인터넷)…§Yerleri arıyorum (internet)…§Đang tra cứu địa điểm (internet)…
Je lis les dates…§Reading the dates…§Leyendo las fechas…§Lendo as datas…§Lese die Daten…§Leggo le date…§กำลังอ่านวันที่…§तारीख़ें पढ़ रहा हूँ…§正在读取日期…§أقرأ التواريخ…§Membaca tanggal…§日付を読み取り中…§날짜를 읽는 중…§Tarihleri okuyorum…§Đang đọc ngày tháng…
Journal enregistré dans le dossier d'arrivée.§Log saved in the destination folder.§Registro guardado en la carpeta de destino.§Registro salvo na pasta de destino.§Protokoll im Zielordner gespeichert.§Registro salvato nella cartella di destinazione.§บันทึกประวัติไว้ในโฟลเดอร์ปลายทางแล้ว§लॉग गंतव्य फ़ोल्डर में सहेजा गया।§日志已保存到目标文件夹。§تم حفظ السجل في مجلد الوجهة.§Catatan disimpan di folder tujuan.§ログを保存先フォルダに保存しました。§기록을 대상 폴더에 저장했습니다.§Günlük hedef klasöre kaydedildi.§Nhật ký đã được lưu trong thư mục đích.
Aperçu : {0} fichiers (les {1} premiers sont affichés)§Preview: {0} files (first {1} shown)§Vista previa: {0} archivos (se muestran los primeros {1})§Pré-visualização: {0} arquivos (primeiros {1} exibidos)§Vorschau: {0} Dateien (die ersten {1} werden angezeigt)§Anteprima: {0} file (mostrati i primi {1})§ตัวอย่าง: {0} ไฟล์ (แสดง {1} ไฟล์แรก)§पूर्वावलोकन: {0} फ़ाइलें (पहली {1} दिखाई गई)§预览：{0} 个文件（显示前 {1} 个）§معاينة: {0} ملفًا (يتم عرض أول {1})§Pratinjau: {0} file ({1} pertama ditampilkan)§プレビュー：{0} 個のファイル（最初の {1} 個を表示）§미리보기: 파일 {0}개(처음 {1}개 표시)§Önizleme: {0} dosya (ilk {1} gösteriliyor)§Xem trước: {0} tệp (hiển thị {1} tệp đầu)
Sans-lieu§No-place§Sin-lugar§Sem-local§Ohne-Ort§Senza-luogo§ไม่ระบุสถานที่§स्थान-नहीं§无地点§بلا-مكان§Tanpa-lokasi§場所なし§장소없음§Yersiz§Không-có-địa-điểm
Sans-appareil§No-camera§Sin-cámara§Sem-câmera§Ohne-Kamera§Senza-fotocamera§ไม่ระบุกล้อง§कैमरा-नहीं§无相机§بلا-كاميرا§Tanpa-kamera§カメラなし§카메라없음§Kamerasız§Không-có-máy-ảnh
Fermer§Close§Cerrar§Fechar§Schließen§Chiudi§ปิด§बंद करें§关闭§إغلاق§Tutup§閉じる§닫기§Kapat§Đóng
Ouvrir le dossier d'arrivée§Open the destination folder§Abrir la carpeta de destino§Abrir a pasta de destino§Zielordner öffnen§Apri la cartella di destinazione§เปิดโฟลเดอร์ปลายทาง§गंतव्य फ़ोल्डर खोलें§打开目标文件夹§فتح مجلد الوجهة§Buka folder tujuan§保存先フォルダを開く§대상 폴더 열기§Hedef klasörü aç§Mở thư mục đích
Coche seulement ce que tu veux.§Tick only what you want.§Marca solo lo que quieras.§Marque apenas o que quiser.§Hake nur an, was du willst.§Spunta solo ciò che vuoi.§ติ๊กเฉพาะสิ่งที่ต้องการ§केवल वही चुनें जो आप चाहते हैं।§只勾选你想要的选项。§حدّد فقط ما تريده.§Centang hanya yang Anda inginkan.§必要なものだけチェックしてください。§원하는 것만 체크하세요.§Yalnızca istediklerini işaretle.§Chỉ đánh dấu những gì bạn muốn.
Tél§Tel§Tel§Tel§Tel§Tel§โทร§फ़ोन§电话§هاتف§Telp§電話§전화§Tel§ĐT
par§by§por§por§von§di§โดย§द्वारा§作者§بواسطة§oleh§作者§제작§yapan§bởi
Durée : {0}§Duration: {0}§Duración: {0}§Duração: {0}§Dauer: {0}§Durata: {0}§ระยะเวลา: {0}§अवधि: {0}§用时：{0}§المدة: {0}§Durasi: {0}§所要時間: {0}§소요 시간: {0}§Süre: {0}§Thời gian: {0}
Erreur : {0}§Error: {0}§Error: {0}§Erro: {0}§Fehler: {0}§Errore: {0}§ข้อผิดพลาด: {0}§त्रुटि: {0}§错误：{0}§خطأ: {0}§Kesalahan: {0}§エラー: {0}§오류: {0}§Hata: {0}§Lỗi: {0}
Format§Format§Formato§Formato§Format§Formato§รูปแบบ§प्रारूप§格式§الصيغة§Format§形式§형식§Biçim§Định dạng
Options§Options§Opciones§Opções§Optionen§Opzioni§ตัวเลือก§विकल्प§选项§خيارات§Opsi§オプション§옵션§Seçenekler§Tùy chọn
⏱ ÉCOULÉ§⏱ ELAPSED§⏱ TRANSCURRIDO§⏱ DECORRIDO§⏱ VERSTRICHEN§⏱ TRASCORSO§⏱ ใช้ไปแล้ว§⏱ बीता समय§⏱ 已用时间§⏱ المنقضي§⏱ BERLALU§⏱ 経過§⏱ 경과§⏱ GEÇEN§⏱ ĐÃ QUA
⌛ RESTE§⌛ REMAINING§⌛ QUEDA§⌛ FALTA§⌛ NOCH§⌛ MANCA§⌛ เหลือ§⌛ शेष§⌛ 剩余§⌛ المتبقي§⌛ SISA§⌛ 残り§⌛ 남음§⌛ KALAN§⌛ CÒN LẠI
Types de fichiers§File types§Tipos de archivo§Tipos de arquivo§Dateitypen§Tipi di file§ชนิดไฟล์§फ़ाइल प्रकार§文件类型§أنواع الملفات§Jenis file§ファイルの種類§파일 형식§Dosya türleri§Loại tệp
Photos (JPG, HEIC, PNG, WebP…)§Photos (JPG, HEIC, PNG, WebP…)§Fotos (JPG, HEIC, PNG, WebP…)§Fotos (JPG, HEIC, PNG, WebP…)§Fotos (JPG, HEIC, PNG, WebP…)§Foto (JPG, HEIC, PNG, WebP…)§รูปภาพ (JPG, HEIC, PNG, WebP…)§फ़ोटो (JPG, HEIC, PNG, WebP…)§照片 (JPG, HEIC, PNG, WebP…)§الصور (JPG, HEIC, PNG, WebP…)§Foto (JPG, HEIC, PNG, WebP…)§写真 (JPG, HEIC, PNG, WebP…)§사진 (JPG, HEIC, PNG, WebP…)§Fotoğraflar (JPG, HEIC, PNG, WebP…)§Ảnh (JPG, HEIC, PNG, WebP…)
RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)§RAW (RAF, DNG, NEF, CR2, ARW…)
Vérifier chaque copie (plus lent, plus sûr)§Verify every copy (slower, safer)§Verificar cada copia (más lento, más seguro)§Verificar cada cópia (mais lento, mais seguro)§Jede Kopie prüfen (langsamer, sicherer)§Verifica ogni copia (più lento, più sicuro)§ตรวจสอบทุกสำเนา (ช้าลงแต่ปลอดภัยกว่า)§हर कॉपी की जाँच करें (धीमा, अधिक सुरक्षित)§验证每个副本（较慢但更安全）§التحقق من كل نسخة (أبطأ وأكثر أمانًا)§Verifikasi setiap salinan (lebih lambat, lebih aman)§すべてのコピーを確認する（遅いが安全）§모든 복사본 확인(느리지만 더 안전)§Her kopyayı doğrula (daha yavaş, daha güvenli)§Kiểm tra từng bản sao (chậm hơn, an toàn hơn)
Mettre la date du fichier = date de prise de vue§Set the file date = shooting date§Poner la fecha del archivo = fecha de captura§Definir a data do arquivo = data da foto§Dateidatum = Aufnahmedatum setzen§Imposta la data del file = data di scatto§ตั้งวันที่ไฟล์ = วันที่ถ่าย§फ़ाइल की तारीख़ = खींचने की तारीख़ करें§将文件日期设为拍摄日期§ضبط تاريخ الملف = تاريخ الالتقاط§Atur tanggal file = tanggal pengambilan§ファイルの日付を撮影日にする§파일 날짜를 촬영 날짜로 설정§Dosya tarihini çekim tarihi yap§Đặt ngày tệp = ngày chụp
Emmener les fichiers associés (.xmp, .aae, .thm…)§Bring along the related files (.xmp, .aae, .thm…)§Llevar los archivos asociados (.xmp, .aae, .thm…)§Levar os arquivos associados (.xmp, .aae, .thm…)§Zugehörige Dateien mitnehmen (.xmp, .aae, .thm…)§Porta con te i file associati (.xmp, .aae, .thm…)§นำไฟล์ที่เกี่ยวข้องไปด้วย (.xmp, .aae, .thm…)§संबंधित फ़ाइलें साथ ले जाएँ (.xmp, .aae, .thm…)§一并处理关联文件 (.xmp, .aae, .thm…)§نقل الملفات المرتبطة (.xmp, .aae, .thm…)§Sertakan file terkait (.xmp, .aae, .thm…)§関連ファイルも一緒に移す (.xmp, .aae, .thm…)§관련 파일도 함께 (.xmp, .aae, .thm…)§İlişkili dosyaları da al (.xmp, .aae, .thm…)§Đi kèm các tệp liên quan (.xmp, .aae, .thm…)
Garder RAW + JPEG ensemble sous le même nom§Keep RAW + JPEG together under the same name§Mantener RAW + JPEG juntos con el mismo nombre§Manter RAW + JPEG juntos com o mesmo nome§RAW + JPEG unter demselben Namen zusammenhalten§Mantieni RAW + JPEG insieme con lo stesso nome§เก็บ RAW + JPEG คู่กันด้วยชื่อเดียวกัน§RAW + JPEG को एक ही नाम से साथ रखें§RAW + JPEG 保持同名配对§إبقاء RAW + JPEG معًا بالاسم نفسه§Pasangkan RAW + JPEG dengan nama yang sama§RAW + JPEG を同じ名前でペアにする§RAW + JPEG를 같은 이름으로 묶기§RAW + JPEG'i aynı adla birlikte tut§Giữ RAW + JPEG cùng tên
Supprimer les dossiers vides du dossier d'origine après déplacement§Remove empty folders from the source folder after moving§Eliminar las carpetas vacías de la carpeta de origen tras mover§Remover as pastas vazias da pasta de origem após mover§Leere Ordner im Quellordner nach dem Verschieben entfernen§Rimuovi le cartelle vuote della cartella di origine dopo lo spostamento§ลบโฟลเดอร์ว่างในโฟลเดอร์ต้นทางหลังการย้าย§स्थानांतरण के बाद स्रोत फ़ोल्डर के खाली फ़ोल्डर हटाएँ§移动后删除源文件夹中的空文件夹§حذف المجلدات الفارغة من المجلد المصدر بعد النقل§Hapus folder kosong di folder sumber setelah dipindahkan§移動後に元フォルダ内の空フォルダを削除する§이동 후 원본 폴더의 빈 폴더 삭제§Taşıdıktan sonra kaynak klasördeki boş klasörleri sil§Xóa thư mục trống trong thư mục nguồn sau khi di chuyển
Si le nom existe déjà avec un contenu différent§If the name already exists with different content§Si el nombre ya existe con contenido distinto§Se o nome já existir com conteúdo diferente§Wenn der Name mit anderem Inhalt schon existiert§Se il nome esiste già con contenuto diverso§หากมีชื่อเดียวกันแต่เนื้อหาต่างกัน§यदि नाम पहले से है पर सामग्री अलग है§如果同名文件已存在但内容不同§إذا كان الاسم موجودًا بمحتوى مختلف§Jika nama sudah ada dengan isi berbeda§同じ名前で内容が異なるファイルがある場合§같은 이름이 있지만 내용이 다른 경우§Aynı ad farklı içerikle zaten varsa§Nếu tên đã tồn tại nhưng nội dung khác
Ajouter -1, -2…§Add -1, -2…§Añadir -1, -2…§Adicionar -1, -2…§-1, -2… anhängen§Aggiungi -1, -2…§เติม -1, -2…§-1, -2… जोड़ें§添加 -1、-2…§إضافة -1، -2…§Tambahkan -1, -2…§-1、-2… を付ける§-1, -2… 붙이기§-1, -2… ekle§Thêm -1, -2…
Ne pas copier§Do not copy§No copiar§Não copiar§Nicht kopieren§Non copiare§ไม่คัดลอก§कॉपी न करें§不复制§عدم النسخ§Jangan salin§コピーしない§복사하지 않음§Kopyalama§Không sao chép
Détail du lieu§Place detail§Detalle del lugar§Detalhe do local§Ortsdetail§Dettaglio del luogo§รายละเอียดสถานที่§स्थान का विवरण§地点详细程度§تفصيل المكان§Detail lokasi§場所の詳細§장소 상세도§Yer ayrıntısı§Mức chi tiết địa điểm
Ville + pays§City + country§Ciudad + país§Cidade + país§Stadt + Land§Città + paese§เมือง + ประเทศ§शहर + देश§城市 + 国家§المدينة + البلد§Kota + negara§都市 + 国§도시 + 국가§Şehir + ülke§Thành phố + quốc gia
Ville seulement§City only§Solo la ciudad§Só a cidade§Nur Stadt§Solo la città§เฉพาะเมือง§केवल शहर§仅城市§المدينة فقط§Kota saja§都市のみ§도시만§Yalnızca şehir§Chỉ thành phố
Pays seulement§Country only§Solo el país§Só o país§Nur Land§Solo il paese§เฉพาะประเทศ§केवल देश§仅国家§البلد فقط§Negara saja§国のみ§국가만§Yalnızca ülke§Chỉ quốc gia
Ouvrir le dossier d'arrivée à la fin§Open the destination folder at the end§Abrir la carpeta de destino al terminar§Abrir a pasta de destino no final§Zielordner am Ende öffnen§Apri la cartella di destinazione alla fine§เปิดโฟลเดอร์ปลายทางเมื่อเสร็จ§अंत में गंतव्य फ़ोल्डर खोलें§完成后打开目标文件夹§فتح مجلد الوجهة في النهاية§Buka folder tujuan di akhir§終了時に保存先フォルダを開く§끝나면 대상 폴더 열기§Bitince hedef klasörü aç§Mở thư mục đích khi xong
Seulement les photos entre deux dates§Only photos between two dates§Solo las fotos entre dos fechas§Apenas as fotos entre duas datas§Nur Fotos zwischen zwei Daten§Solo le foto tra due date§เฉพาะรูปที่อยู่ระหว่างสองวันที่§केवल दो तारीख़ों के बीच की फ़ोटो§仅限两个日期之间的照片§الصور بين تاريخين فقط§Hanya foto di antara dua tanggal§2つの日付の間の写真のみ§두 날짜 사이의 사진만§Yalnızca iki tarih arasındaki fotoğraflar§Chỉ ảnh trong khoảng hai ngày
du§from§desde§de§von§dal§จาก§से§从§من§dari§開始§부터§başlangıç§từ
au§to§hasta§até§bis§al§ถึง§तक§到§إلى§sampai§終了§까지§bitiş§đến
(AAAA-MM-JJ)§(YYYY-MM-DD)§(AAAA-MM-DD)§(AAAA-MM-DD)§(JJJJ-MM-TT)§(AAAA-MM-GG)§(ปปปป-ดด-วว)§(YYYY-MM-DD)§(YYYY-MM-DD)§(YYYY-MM-DD)§(YYYY-MM-DD)§(YYYY-MM-DD)§(YYYY-MM-DD)§(YYYY-AA-GG)§(YYYY-MM-DD)
Annuler le dernier rangement§Undo the last sort§Deshacer el último orden§Desfazer a última organização§Letztes Sortieren rückgängig machen§Annulla l'ultimo ordinamento§ยกเลิกการจัดเรียงล่าสุด§पिछली छँटाई पूर्ववत करें§撤销上次整理§التراجع عن آخر ترتيب§Batalkan pengaturan terakhir§前回の整理を元に戻す§마지막 정리 되돌리기§Son düzenlemeyi geri al§Hoàn tác lần sắp xếp gần nhất
Rien à annuler : le dernier rangement était une copie, tes originaux n'ont pas bougé.§Nothing to undo: the last sort was a copy, your originals did not move.§Nada que deshacer: el último orden fue una copia, tus originales no se movieron.§Nada a desfazer: a última organização foi uma cópia, seus originais não se moveram.§Nichts rückgängig zu machen: das letzte Sortieren war eine Kopie, deine Originale wurden nicht verschoben.§Niente da annullare: l'ultimo ordinamento era una copia, i tuoi originali non si sono mossi.§ไม่มีอะไรให้ยกเลิก: การจัดเรียงล่าสุดเป็นการคัดลอก ต้นฉบับของคุณไม่ได้ถูกย้าย§पूर्ववत करने के लिए कुछ नहीं: पिछली छँटाई कॉपी थी, आपकी मूल फ़ाइलें नहीं हिलीं।§没有可撤销的内容：上次整理是复制，原文件未被移动。§لا شيء للتراجع عنه: كان آخر ترتيب نسخًا ولم تتحرك ملفاتك الأصلية.§Tidak ada yang dibatalkan: pengaturan terakhir berupa salinan, file asli Anda tidak berpindah.§元に戻すものはありません：前回はコピーだったので、元のファイルは動いていません。§되돌릴 것이 없습니다: 마지막 정리는 복사였으며 원본은 이동하지 않았습니다.§Geri alınacak bir şey yok: son düzenleme bir kopyaydı, orijinallerin yerinden oynamadı.§Không có gì để hoàn tác: lần sắp xếp gần nhất là sao chép, bản gốc của bạn không bị di chuyển.
{0} fichiers remis à leur place · {1} erreurs§{0} files put back · {1} errors§{0} archivos devueltos a su sitio · {1} errores§{0} arquivos devolvidos ao lugar · {1} erros§{0} Dateien zurückgelegt · {1} Fehler§{0} file rimessi al loro posto · {1} errori§คืนไฟล์ {0} ไฟล์ · ข้อผิดพลาด {1}§{0} फ़ाइलें वापस रखीं · {1} त्रुटियाँ§已还原 {0} 个文件 · 错误 {1}§تمت إعادة {0} ملفًا · {1} أخطاء§{0} file dikembalikan · {1} kesalahan§{0} 個のファイルを戻しました · エラー {1} 件§파일 {0}개 복원 · 오류 {1}개§{0} dosya yerine konuldu · {1} hata§Đã trả {0} tệp về chỗ cũ · {1} lỗi
Date invalide (utilise AAAA-MM-JJ).§Invalid date (use YYYY-MM-DD).§Fecha no válida (usa AAAA-MM-DD).§Data inválida (use AAAA-MM-DD).§Ungültiges Datum (nutze JJJJ-MM-TT).§Data non valida (usa AAAA-MM-GG).§วันที่ไม่ถูกต้อง (ใช้ ปปปป-ดด-วว)§अमान्य तारीख़ (YYYY-MM-DD उपयोग करें)।§日期无效（请使用 YYYY-MM-DD）。§تاريخ غير صالح (استخدم YYYY-MM-DD).§Tanggal tidak valid (gunakan YYYY-MM-DD).§日付が正しくありません（YYYY-MM-DD で入力）。§날짜가 올바르지 않습니다(YYYY-MM-DD 사용).§Geçersiz tarih (YYYY-AA-GG kullan).§Ngày không hợp lệ (dùng YYYY-MM-DD).
Modèles rapides§Quick presets§Modelos rápidos§Modelos rápidos§Schnellvorlagen§Modelli rapidi§แบบด่วน§त्वरित टेम्पलेट§快速模板§قوالب سريعة§Preset cepat§クイック設定§빠른 설정§Hızlı şablonlar§Mẫu nhanh
Lieu en premier (avant l'année)§Place first (before the year)§Lugar primero (antes del año)§Local primeiro (antes do ano)§Ort zuerst (vor dem Jahr)§Luogo per primo (prima dell'anno)§สถานที่ก่อน (ก่อนปี)§स्थान पहले (वर्ष से पहले)§地点优先（在年份之前）§المكان أولاً (قبل السنة)§Lokasi lebih dulu (sebelum tahun)§場所を先に（年の前）§장소 먼저(연도 앞)§Önce yer (yıldan önce)§Địa điểm trước (trước năm)'''
TR = {}
for _l in _ROWS.split("\n"):
    _f = _l.split("§")
    if len(_f) == 15:
        TR[_f[0]] = _f

_LANG = ["fr"]


def t(fr, *a):
    """Traduit une phrase (la phrase française sert de clé)."""
    row = TR.get(fr)
    i = CODES.index(_LANG[0]) if _LANG[0] in CODES else 0
    s = row[i] if row and row[i] else fr
    return s.format(*a) if a else s


MOIS = {
    "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
    "en": "January February March April May June July August September October November December",
    "es": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
    "pt": "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro",
    "de": "Januar Februar März April Mai Juni Juli August September Oktober November Dezember",
    "it": "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre",
    "th": "มกราคม กุมภาพันธ์ มีนาคม เมษายน พฤษภาคม มิถุนายน กรกฎาคม สิงหาคม กันยายน ตุลาคม พฤศจิกายน ธันวาคม",
    "hi": "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर",
    "zh": "一月 二月 三月 四月 五月 六月 七月 八月 九月 十月 十一月 十二月",
    "ar": "يناير فبراير مارس أبريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر نوفمبر ديسمبر",
    "id": "Januari Februari Maret April Mei Juni Juli Agustus September Oktober November Desember",
    "ja": "1月 2月 3月 4月 5月 6月 7月 8月 9月 10月 11月 12月",
    "ko": "1월 2월 3월 4월 5월 6월 7월 8월 9월 10월 11월 12월",
    "tr": "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık",
    "vi": "Tháng-1 Tháng-2 Tháng-3 Tháng-4 Tháng-5 Tháng-6 Tháng-7 Tháng-8 Tháng-9 Tháng-10 Tháng-11 Tháng-12",
}


def nom_mois(m, code):
    s = MOIS.get(code, MOIS["fr"]).split()[m - 1].replace("-", " ")
    return s[:1].upper() + s[1:]


# ------------------------------------------------------- FORMATS (listes au choix)
def l_annee(dt, c):
    return [dt.strftime("%Y"), dt.strftime("%y")]


def l_mois(dt, c):
    n = nom_mois(dt.month, c)
    return ["%02d" % dt.month, n, "%02d - %s" % (dt.month, n)]


def l_jour(dt, c):
    return ["%02d" % dt.day, dt.strftime("%Y-%m-%d"), dt.strftime("%d-%m-%Y")]


def l_date(dt, c):
    return [dt.strftime("%Y%m%d"), dt.strftime("%Y-%m-%d"), dt.strftime("%d-%m-%Y"),
            dt.strftime("%Y_%m_%d"), "%02d %s %d" % (dt.day, nom_mois(dt.month, c), dt.year)]


def l_heure(dt, c):
    return [dt.strftime("%H%M%S"), "%02dh%02d" % (dt.hour, dt.minute), dt.strftime("%H-%M-%S"),
            "%02dh%02dm%02d" % (dt.hour, dt.minute, dt.second)]


SEPS = ["_", "-", " ", ""]


def _pick(lst, i):
    return lst[i if 0 <= i < len(lst) else 0]


def _ts(dt):
    """Date -> secondes, sans planter sous Windows pour les dates avant 1970 ou absurdes (Errno 22)."""
    try:
        v = dt.timestamp()
        return v if v > 0 else 0
    except (OSError, OverflowError, ValueError):
        return 0


def propre(s):
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "", str(s or ""))
    return s.strip(" .")


# ------------------------------------------------------------- LECTURE EXIF / GPS
def _exif_tiff(d, base):
    if d[base:base + 2] not in (b"II", b"MM"):
        return {}
    e = "<" if d[base:base + 2] == b"II" else ">"

    def u16(o):
        return struct.unpack(e + "H", d[base + o:base + o + 2])[0]

    def u32(o):
        return struct.unpack(e + "L", d[base + o:base + o + 4])[0]

    def ifd(off):
        out = {}
        try:
            for k in range(min(u16(off), 300)):
                p = off + 2 + 12 * k
                out[u16(p)] = (u16(p + 2), u32(p + 4), p + 8)
        except struct.error:
            pass
        return out

    def asc(ent):
        _t, c, pos = ent
        o = pos if c <= 4 else u32(pos)
        return d[base + o:base + o + c].split(b"\0")[0].decode("latin-1", "ignore").strip()

    res = {}
    try:
        i0 = ifd(u32(4))
        if 0x010F in i0 or 0x0110 in i0:
            mk = asc(i0[0x010F]) if 0x010F in i0 else ""
            md = asc(i0[0x0110]) if 0x0110 in i0 else ""
            res["cam"] = (md if mk and md.upper().startswith(mk.upper()[:4]) else (mk + " " + md)).strip()
        txt = ""
        if 0x8769 in i0:
            ex = ifd(u32(i0[0x8769][2]))
            for tg in (0x9003, 0x9004):
                if tg in ex:
                    txt = asc(ex[tg])
                    break
        if not txt and 0x0132 in i0:
            txt = asc(i0[0x0132])
        m = re.match(r"(\d{4}):(\d\d):(\d\d)[ T](\d\d):(\d\d):(\d\d)", txt)
        if m and m.group(1) != "0000":
            try:
                res["dt"] = datetime(*[int(x) for x in m.groups()])
            except ValueError:
                pass
        if 0x8825 in i0:
            g = ifd(u32(i0[0x8825][2]))
            if all(k in g for k in (1, 2, 3, 4)):
                def coord(tag):
                    o = u32(g[tag][2])
                    v = [u32(o + 8 * i) / float(max(1, u32(o + 8 * i + 4))) for i in range(3)]
                    return v[0] + v[1] / 60.0 + v[2] / 3600.0
                lat, lon = coord(2), coord(4)
                if d[base + g[1][2]:base + g[1][2] + 1] == b"S":
                    lat = -lat
                if d[base + g[3][2]:base + g[3][2] + 1] == b"W":
                    lon = -lon
                if abs(lat) > 1e-6 or abs(lon) > 1e-6:
                    res["gps"] = (lat, lon)
    except (struct.error, IndexError, KeyError):
        pass
    return res


def _exif_jpeg(d, debut=0):
    i = debut + 2
    while i + 4 <= len(d):
        if d[i] != 0xFF:
            return {}
        mk, ln = d[i + 1], struct.unpack(">H", d[i + 2:i + 4])[0]
        if mk == 0xE1 and d[i + 4:i + 10] == b"Exif\0\0":
            return _exif_tiff(d, i + 10)
        if mk == 0xDA:
            return {}
        i += 2 + ln
    return {}


def lire_infos(chemin):
    """{'dt','gps','cam'} lus dans JPEG, RAF Fuji, TIFF/DNG et RAW à base TIFF ; sinon {}."""
    try:
        r = {}
        for taille in (256 << 10, 4 << 20):      # petite lecture d'abord (rapide), grande si besoin
            with open(chemin, "rb") as f:
                d = f.read(taille)
            r = _infos_depuis(d)
            if r.get("dt") or len(d) < taille:
                break
        return r
    except Exception:
        pass
    return {}


def _infos_depuis(d):
    try:
        if d[:2] == b"\xff\xd8":
            return _exif_jpeg(d)
        if d[:15] == b"FUJIFILMCCD-RAW":
            off = struct.unpack(">L", d[84:88])[0]
            if d[off:off + 2] == b"\xff\xd8":
                return _exif_jpeg(d, off)
            return {}
        if d[:4] in (b"II*\x00", b"MM\x00*") or d[:4] == b"IIRO":
            return _exif_tiff(d, 0)
    except Exception:
        pass
    return {}


def date_du_nom(nom):
    m = re.search(r"((?:19|20)\d{2})[-_.]?(\d{2})[-_.]?(\d{2})(?:[-_. T]?(\d{2})[-_.]?(\d{2})[-_.]?(\d{2}))?", nom)
    if not m:
        return None
    try:
        g = [int(x) if x else 0 for x in m.groups()]
        return datetime(g[0], g[1], g[2], g[3], g[4], g[5])
    except ValueError:
        return None


# -------------------------------------------------------------- NOM DE LIEU (GPS)
class Lieux:
    """GPS -> 'Ville-Pays' via Nominatim (OpenStreetMap, gratuit, 1 requête/s), mémorisé."""

    def __init__(self):
        self.cache, self.echecs, self.dernier, self.sale = {}, 0, 0.0, False
        try:
            with open(LIEUX_CACHE, "r", encoding="utf-8") as f:
                self.cache = json.load(f)
        except Exception:
            pass

    def nom(self, lat, lon, lang="fr"):
        ck = "v2:%.2f,%.2f,%s" % (lat, lon, lang)
        if ck in self.cache:
            return self.cache[ck] or None
        if self.echecs >= 3:
            return None
        pause = 1.1 - (time.time() - self.dernier)
        if pause > 0:
            time.sleep(pause)
        self.dernier = time.time()
        url = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode(
            {"format": "jsonv2", "zoom": 10, "addressdetails": 1, "accept-language": lang,
             "lat": "%.5f" % lat, "lon": "%.5f" % lon})
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "PhotoMovePro/1.0"})
            with urllib.request.urlopen(req, timeout=10) as r:
                j = json.loads(r.read().decode("utf-8"))
        except Exception:
            self.echecs += 1
            return None
        self.echecs = 0
        a = j.get("address") or {}
        ville = ""
        for c in ("city", "town", "village", "municipality", "city_district", "suburb", "county", "state"):
            if a.get(c):
                ville = a[c]
                break
        res = "%s|%s" % (re.sub(r"\s+", "-", propre(ville)),
                         re.sub(r"\s+", "-", propre(a.get("country", ""))))
        if res == "|":
            res = ""
        self.cache[ck] = res
        self.sale = True
        return res or None

    def sauver(self):
        if self.sale:
            try:
                with open(LIEUX_CACHE, "w", encoding="utf-8") as f:
                    json.dump(self.cache, f, ensure_ascii=False)
            except OSError:
                pass
            self.sale = False


def detail_lieu(lieu, n):
    """'Ville|Pays' -> selon le détail choisi (0 ville+pays, 1 ville, 2 pays)."""
    if not lieu:
        return None
    if "|" not in lieu:
        return lieu
    v, p = lieu.split("|", 1)
    r = {0: "-".join(x for x in (v, p) if x), 1: v or p, 2: p or v}.get(n, "")
    return r or None


# ------------------------------------------------ CONSTRUCTION DES DOSSIERS ET NOMS
def dossier_relatif(dt, lieu, cam, o):
    """Chemin relatif du dossier d'arrivée ('' si pas de rangement en dossiers)."""
    if not o["fold"]:
        return ""
    c = o["mlang"]
    dates = []
    if o["f_year"]:
        dates.append(_pick(l_annee(dt, c), o["fy"]))
    if o["f_month"]:
        dates.append(_pick(l_mois(dt, c), o["fm"]))
    if o["f_day"]:
        dates.append(_pick(l_jour(dt, c), o["fd"]))
    place = [lieu or t("Sans-lieu")] if o["f_place"] else []
    cams = [re.sub(r"\s+", "-", cam) if cam else t("Sans-appareil")] if o["f_cam"] else []
    parts = (place + dates if o.get("place_first") else dates + place) + cams
    parts = [propre(p) for p in parts if propre(p)]
    if not parts:
        return ""
    if o["niv"] == "niveau":
        return os.path.join(*parts)
    return "-".join(parts)


def nom_fichier(nom, dt, lieu, gps, cam, o, num):
    stem, ext = os.path.splitext(nom)
    if o["lower"]:
        ext = ext.lower()
    if not o["rename"]:
        return stem + ext
    c = o["mlang"]
    p = []
    if o["n_date"]:
        p.append(_pick(l_date(dt, c), o["fdate"]))
    if o["n_time"]:
        p.append(_pick(l_heure(dt, c), o["ftime"]))
    if o["n_place"] and lieu:
        p.append(lieu)
    if o["n_coord"] and gps:
        p.append("%.4f%s_%.4f%s" % (abs(gps[0]), "N" if gps[0] >= 0 else "S",
                                    abs(gps[1]), "E" if gps[1] >= 0 else "W"))
    if o["n_cam"] and cam:
        p.append(re.sub(r"\s+", "-", cam))
    if o["n_orig"]:
        p.append(stem)
    if o["n_num"]:
        p.append("%03d" % num)
    p = [propre(x) for x in p if propre(x)]
    if not p:
        return stem + ext
    return SEPS[o["sep"] if 0 <= o["sep"] < len(SEPS) else 0].join(p) + ext


# ---------------------------------------------------------------- PLAN + EXECUTION
def sha1(chemin):
    h = hashlib.sha1()
    with open(chemin, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def identiques(a, b):
    try:
        return os.path.getsize(a) == os.path.getsize(b) and sha1(a) == sha1(b)
    except OSError:
        return False


def lire_date_option(txt):
    try:
        return datetime.strptime(txt.strip(), "%Y-%m-%d")
    except Exception:
        return None


def construire_plan(o, rapport, stop):
    src, dst = os.path.abspath(o["src"]), os.path.abspath(o["dst"])
    exts = set()
    if o.get("t_photo", True):
        exts |= EXT_IMG
    if o.get("t_raw", True):
        exts |= EXT_RAW
    if o["videos"]:
        exts |= EXT_VIDEOS
    d_deb = lire_date_option(o.get("d_from", "")) if o.get("usedate") else None
    d_fin = lire_date_option(o.get("d_to", "")) if o.get("usedate") else None
    if d_fin:
        d_fin = d_fin.replace(hour=23, minute=59, second=59)
    fichiers = []
    for rep, dossiers, noms in os.walk(src):
        ra = os.path.abspath(rep)
        if dst.lower() != src.lower() and (ra.lower() == dst.lower() or ra.lower().startswith(dst.lower() + os.sep)):
            dossiers[:] = []
            continue
        if not o["sub"]:
            dossiers[:] = []
        for n in noms:
            if n.startswith(".") or n.lower().endswith(".part"):
                continue
            if os.path.splitext(n)[1].lower() in exts:
                fichiers.append(os.path.join(rep, n))
        if stop.is_set():
            return []
    if not fichiers:
        return []
    rapport(0.0, t("Je lis les dates…"))
    veut_lieu = (o["fold"] and o["f_place"]) or (o["rename"] and o["n_place"])
    n = len(fichiers)

    def lire(p):
        if stop.is_set():
            return None
        inf = lire_infos(p)
        dt = inf.get("dt")
        if dt is None and o["fallback"]:
            dt = date_du_nom(os.path.basename(p))
        if dt is None:
            try:
                dt = datetime.fromtimestamp(os.path.getmtime(p))
            except OSError:
                dt = datetime.now()
        try:
            taille = os.path.getsize(p)
        except OSError:
            taille = 0
        return (p, dt, inf.get("gps"), inf.get("cam", ""), taille)

    infos = []
    # lecture des dates en parallèle (disque + processeur) : beaucoup plus rapide sur des milliers de photos
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for i, r in enumerate(ex.map(lire, fichiers)):
            if stop.is_set():
                return []
            if r is None:
                continue
            if (d_deb and r[1] < d_deb) or (d_fin and r[1] > d_fin):
                continue
            infos.append(r)
            if i % 20 == 0:
                rapport(0.5 * i / n, t("Je lis les dates…"))
    infos.sort(key=lambda x: (x[1], os.path.basename(x[0]).lower()))
    lieux = Lieux() if veut_lieu else None
    plan, pris = [], {}
    paires = {}          # (dossier, nom sans extension) -> (num, lieu) pour garder RAW+JPEG sous le même nom
    listes = {}          # contenu des dossiers d'origine (fichiers associés)
    for i, (p, dt, gps, cam, taille) in enumerate(infos):
        if stop.is_set():
            return []
        cle = (os.path.dirname(p).lower(), os.path.splitext(os.path.basename(p))[0].lower())
        if o.get("pair", True) and cle in paires:
            num, lieu = paires[cle]
        else:
            num = len(paires) + 1 if o.get("pair", True) else i + 1
            lieu = None
            if lieux and gps:
                if i % 5 == 0:
                    rapport(0.5 + 0.5 * i / n, t("Je cherche les lieux (internet)…"))
                lieu = detail_lieu(lieux.nom(gps[0], gps[1], o["mlang"]), o.get("pdetail", 0))
            paires[cle] = (num, lieu)
        rel = dossier_relatif(dt, lieu, cam, o)
        nom = propre(nom_fichier(os.path.basename(p), dt, lieu, gps, cam, o, num)) or os.path.basename(p)
        dossier = os.path.join(dst, rel) if rel else dst
        cible = os.path.join(dossier, nom)
        stem, ext = os.path.splitext(nom)
        k, doublon = 0, False
        while True:
            cl = cible.lower()
            if cl in pris:
                if identiques(p, pris[cl]):
                    doublon = True
                    break
            elif os.path.exists(cible):
                if os.path.abspath(cible).lower() == os.path.abspath(p).lower():
                    doublon = True      # déjà à sa place
                    break
                if identiques(p, cible):
                    doublon = True
                    break
            else:
                break
            if o.get("collide", 0) == 1:
                doublon = True          # « ne pas copier » si le nom existe avec un autre contenu
                break
            k += 1
            cible = os.path.join(dossier, "%s-%d%s" % (stem, k, ext))
        if not doublon:
            pris[cible.lower()] = p
        plan.append({"src": p, "dst": cible, "dup": doublon, "size": taille, "ts": _ts(dt)})
        if o.get("sidecars", True) and not doublon:
            d0 = os.path.dirname(p)
            if d0 not in listes:
                try:
                    listes[d0] = os.listdir(d0)
                except OSError:
                    listes[d0] = []
            base = os.path.basename(p)
            stem0 = os.path.splitext(base)[0]
            final_stem = os.path.splitext(os.path.basename(cible))[0]
            for f in listes[d0]:
                fl = f.lower()
                nouveau = None
                for se in EXT_SIDE:
                    if fl == (stem0 + se).lower():
                        nouveau = final_stem + se
                    elif fl == (base + se).lower():
                        nouveau = os.path.basename(cible) + se
                if nouveau:
                    sp = os.path.join(d0, f)
                    sc = os.path.join(dossier, nouveau)
                    if pris.get(sc.lower()) == sp:
                        continue        # déjà prévu (ex. RAW + JPEG qui partagent le même .xmp)
                    try:
                        ts2 = os.path.getsize(sp)
                    except OSError:
                        ts2 = 0
                    plan.append({"src": sp, "dst": sc, "size": ts2, "ts": _ts(dt),
                                 "dup": os.path.exists(sc) or sc.lower() in pris})
                    pris[sc.lower()] = sp
    if lieux:
        lieux.sauver()
    return plan


def meme_disque(a, b):
    try:
        while not os.path.exists(b):
            nb = os.path.dirname(b)
            if nb == b:
                break
            b = nb
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return False


def executer(plan, o, rapport, stop):
    """Copie (ou déplace) en vérifiant. Retourne un dict de résultats."""
    deplacer = o["mode"] == "move"
    verifier = bool(o.get("verify", True))
    ok = dup = err = 0
    erreurs = []
    lignes = []
    total = max(1, sum(it.get("size", 0) + 4096 for it in plan if not it["dup"]))
    fait = 0
    n = len(plan)
    for i, it in enumerate(plan):
        if stop.is_set():
            break
        rapport(fait / total, t("Je range {0} / {1}…", i + 1, n))
        if it["dup"]:
            dup += 1
            lignes.append(("doublon", it["src"], it["dst"]))
            continue
        tmp = it["dst"] + ".part"
        try:
            os.makedirs(os.path.dirname(it["dst"]), exist_ok=True)
            if deplacer and meme_disque(it["src"], it["dst"]):
                # même disque : simple changement d'adresse, aucune donnée recopiée (instantané et sûr)
                os.replace(it["src"], it["dst"])
            else:
                shutil.copy2(it["src"], tmp)
                if os.path.getsize(tmp) != os.path.getsize(it["src"]):
                    raise IOError("taille différente")
                if (deplacer or verifier) and sha1(tmp) != sha1(it["src"]):
                    raise IOError("empreinte différente")
                os.replace(tmp, it["dst"])
                if deplacer:
                    os.remove(it["src"])
            if o.get("usedate_fichier") and it.get("ts"):
                try:
                    os.utime(it["dst"], (it["ts"], it["ts"]))
                except OSError:
                    pass
            ok += 1
            lignes.append(("deplace" if deplacer else "copie", it["src"], it["dst"]))
        except Exception as e:
            err += 1
            erreurs.append("%s : %s" % (os.path.basename(it["src"]), e))
            lignes.append(("erreur", it["src"], str(e)))
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
        fait += it.get("size", 0) + 4096
    vides = 0
    if deplacer and o.get("rmempty") and not stop.is_set():
        vides = supprimer_dossiers_vides(o["src"], o["dst"])
    journal = ""
    try:
        journal = os.path.join(o["dst"], "journal_PHOTO_MOVE_%s.csv" % datetime.now().strftime("%Y%m%d_%H%M%S"))
        with open(journal, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["action", "source", "destination"])
            w.writerows(lignes)
    except OSError:
        journal = ""
    return {"ok": ok, "dup": dup, "err": err, "erreurs": erreurs, "journal": journal,
            "arrete": stop.is_set(), "vides": vides}


def supprimer_dossiers_vides(src, dst):
    """Enlève seulement les dossiers VIDES du dossier d'origine (jamais un dossier qui contient quelque chose)."""
    src, dst = os.path.abspath(src), os.path.abspath(dst)
    n = 0
    for rep, _d, _f in os.walk(src, topdown=False):
        ra = os.path.abspath(rep)
        if ra == src or ra.lower() == dst.lower() or ra.lower().startswith(dst.lower() + os.sep):
            continue
        try:
            os.rmdir(ra)           # échoue tout seul si le dossier n'est pas vide
            n += 1
        except OSError:
            pass
    return n


def annuler_journal(chemin):
    """Remet à leur place les fichiers DÉPLACÉS d'après un journal. Retourne (remis, erreurs) ou None."""
    lignes = []
    with open(chemin, "r", newline="", encoding="utf-8-sig") as f:
        for r in csv.reader(f, delimiter=";"):
            if len(r) >= 3 and r[0] == "deplace":
                lignes.append(r)
    if not lignes:
        return None
    ok = err = 0
    for _a, orig, nouv in reversed(lignes):
        try:
            if os.path.exists(nouv) and not os.path.exists(orig):
                os.makedirs(os.path.dirname(orig), exist_ok=True)
                os.replace(nouv, orig)
                ok += 1
            else:
                err += 1
        except OSError:
            err += 1
    return ok, err


# ----------------------------------------------------------------- REGLAGES
def charger_cfg():
    try:
        with open(REGLAGES, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def sauver_cfg(cfg):
    try:
        with open(REGLAGES, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


DEFAUTS = {"src": "", "dst": "", "sub": True, "mode": "copy", "videos": False, "fallback": True,
           "fold": True, "niv": "niveau", "f_year": True, "f_month": True, "f_day": True,
           "f_place": False, "f_cam": False, "fy": 0, "fm": 2, "fd": 0, "mlang": "fr",
           "rename": False, "n_date": True, "n_time": True, "n_place": False, "n_coord": False,
           "n_cam": False, "n_orig": True, "n_num": False, "fdate": 0, "ftime": 0, "sep": 0,
           "lower": True, "t_photo": True, "t_raw": True, "verify": True, "usedate_fichier": False,
           "sidecars": True, "pair": True, "rmempty": False, "collide": 0, "pdetail": 0,
           "openend": False, "place_first": False, "usedate": False, "d_from": "", "d_to": ""}

ECH = {"dt": datetime(2026, 11, 14, 14, 30, 5), "lieu": "Pattaya-Thaïlande",
       "gps": (12.9236, 100.8825), "cam": "FUJIFILM-X-T5", "nom": "DSCF1234.RAF"}

# ------------------------------------------------------------------- INTERFACE
DARK, BARRE, FG = "#1a1a1a", "#1d272f", "#e0e0e0"
VERT, ROUGE, ORANGE, JAUNE = "#1e8e3e", "#c62828", "#e37400", "#FFD600"
COUL = ["#1565c0", "#6a1b9a", "#00838f", "#c2185b", "#2e7d32"]


def mix(c1, c2, f):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * f) for i in range(3))


def couleur_sable(f):
    stops = [(0.0, (229, 57, 53)), (0.45, (251, 140, 0)), (0.75, (253, 216, 53)), (1.0, (67, 160, 71))]
    f = max(0.0, min(1.0, f))
    for (f0, c0), (f1, c1) in zip(stops, stops[1:]):
        if f <= f1:
            k = (f - f0) / (f1 - f0)
            return "#%02x%02x%02x" % tuple(int(c0[j] + (c1[j] - c0[j]) * k) for j in range(3))
    return "#43a047"


def _bez(p0, p1, p2, p3, n=48):
    pts = []
    for i in range(n + 1):
        u = i / float(n)
        a, b, c, d = (1 - u) ** 3, 3 * u * (1 - u) ** 2, 3 * u * u * (1 - u), u ** 3
        pts.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return pts


# Sablier 3D : mêmes formes que dans NETTOYAGE ANDROID PRO (repère 150 x 220)
HG_HAUT = _bez((120, 28), (120, 70), (88, 92), (80, 110))
HG_BAS = _bez((80, 110), (88, 128), (120, 150), (120, 192))


def _interp(tab, y):
    if y <= tab[0][1]:
        return tab[0][0]
    for (x0, y0), (x1, y1) in zip(tab, tab[1:]):
        if y <= y1:
            return x0 + (x1 - x0) * ((y - y0) / (y1 - y0) if y1 != y0 else 0)
    return tab[-1][0]


def _contour(moitie):
    return moitie + [(150 - x, y) for x, y in reversed(moitie)]


HG_HAUT_T = [(x, y) for x, y in HG_HAUT]
HG_BAS_T = [(x, y) for x, y in HG_BAS]
HG_CONTOUR_H = _contour(HG_HAUT)
HG_CONTOUR_B = _contour(HG_BAS)


def fmt_duree(sec):
    if sec is None or sec < 0:
        return "--:--"
    sec = int(sec)
    h, r = divmod(sec, 3600)
    m, s_ = divmod(r, 60)
    return "%d:%02d:%02d" % (h, m, s_) if h else "%02d:%02d" % (m, s_)


ECH_F = [1.0]


def F(n):
    """Taille de police adaptée à l'écran (petit écran + zoom Windows -> un peu plus petit, sans ascenseur)."""
    return max(8, int(round(n * ECH_F[0])))




# ======================================================================================
#  NOUVELLE INTERFACE EN PAGES (assistant) — le moteur ci-dessus n'est pas modifié
# ======================================================================================
P_ACC, P_SRC, P_DST, P_FOLD, P_NAME, P_OPT, P_CHK, P_RUN = range(8)
COUL_P = ["#37474F", "#1565c0", "#6a1b9a", "#00838f", "#c2185b", "#2e7d32", "#e37400", "#1e8e3e"]
NOMS_P = [("🏠", "Accueil", "Home"), ("📷", "Photos", "Photos"), ("📁", "Arrivée", "Destination"),
          ("🗂", "Dossiers", "Folders"), ("✏", "Noms", "Names"), ("⚙", "Options", "Options"),
          ("✅", "Vérifier", "Check"), ("▶", "Rangement", "Sorting")]
PDF_FR = "PHOTO_MOVE_PRO_mode_emploi.pdf"
PDF_EN = "PHOTO_MOVE_PRO_user_guide.pdf"


def L(fr, en, *a):
    """Texte de l'assistant : les 15 langues si la phrase est dans la table, sinon français ou anglais."""
    if fr in TR:
        s = t(fr)
    else:
        s = fr if _LANG[0] == "fr" else en
    return s.format(*a) if a else s


# ---- textes d'aide : (titre, texte) en français / anglais
AIDE = {
    P_ACC: ("Bienvenue", "Welcome",
            "PHOTO MOVE PRO range tes photos tout seul : il lit la date de prise de vue (et le lieu GPS s'il existe) "
            "dans chaque photo, puis il les met dans des dossiers bien rangés (par année, mois, jour, lieu…) et peut les renommer.\n\n"
            "Tu n'as rien à connaître : l'assistant te pose une question par page. Tu réponds, tu cliques sur « Suivant », "
            "et à la fin tu vois un APERÇU de ce qui sera fait avant de lancer quoi que ce soit.\n\n"
            "En mode COPIER tes photos d'origine ne bougent jamais. En mode DÉPLACER, l'original n'est effacé qu'après "
            "avoir vérifié que la copie est parfaite.",
            "PHOTO MOVE PRO sorts your photos by itself: it reads the date each picture was taken (and the GPS place if any) "
            "and puts them in tidy folders (by year, month, day, place…), and can rename them.\n\n"
            "You need no technical knowledge: the assistant asks one question per page. You answer, click “Next”, "
            "and at the end you see a PREVIEW of what will be done before anything starts.\n\n"
            "In COPY mode your original photos never move. In MOVE mode, the original is deleted only after "
            "the copy has been checked to be perfect."),
    P_SRC: ("Page 1 — Où sont tes photos ?", "Page 1 — Where are your photos?",
            "Clique sur le gros bouton « Choisir le dossier » puis sélectionne le dossier qui contient les photos à ranger : "
            "une carte mémoire, un disque dur, un dossier « Images » du PC…\n\n"
            "Le logiciel compte ensuite les photos trouvées pour que tu saches que c'est le bon dossier.\n\n"
            "« Aussi les sous-dossiers » : si tes photos sont réparties dans plusieurs dossiers, laisse coché.\n"
            "« Aussi les vidéos » : coche si tu veux ranger tes films avec tes photos.\n\n"
            "À cette étape RIEN n'est modifié : tu choisis seulement.",
            "Click the big “Choose the folder” button and select the folder that contains the photos to sort: "
            "a memory card, a hard disk, your PC “Pictures” folder…\n\n"
            "The software then counts the photos found so you know it is the right folder.\n\n"
            "“Also sub-folders”: if your photos are spread over several folders, leave it ticked.\n"
            "“Also videos”: tick it if you want to sort your films together with your photos.\n\n"
            "At this step NOTHING is modified: you only choose."),
    P_DST: ("Page 2 — Où les ranger ?", "Page 2 — Where to put them?",
            "D'abord, choisis COPIER ou DÉPLACER :\n"
            "• COPIER (conseillé) : tes photos d'origine restent où elles sont, le logiciel en fait des copies bien rangées.\n"
            "• DÉPLACER : les photos quittent leur dossier d'origine. Chaque photo n'est effacée qu'après avoir vérifié que la copie est identique.\n\n"
            "Ensuite, choisis le « dossier d'arrivée » : c'est là que les photos rangées seront placées. "
            "Il doit être EN DEHORS du dossier des photos. Tu peux en créer un nouveau avec le bouton « Créer un nouveau dossier » de la fenêtre de choix.",
            "First choose COPY or MOVE:\n"
            "• COPY (recommended): your original photos stay where they are, the software makes tidy copies.\n"
            "• MOVE: the photos leave their original folder. Each photo is deleted only after the copy has been checked to be identical.\n\n"
            "Then choose the “destination folder”: this is where the sorted photos will be placed. "
            "It must be OUTSIDE the photos folder. You can create a new one with the “Make new folder” button in the choice window."),
    P_FOLD: ("Page 3 — Les dossiers", "Page 3 — The folders",
             "Ici tu décides comment les photos sont rangées dans le dossier d'arrivée.\n\n"
             "Le plus simple : clique sur un des « Modèles rapides » (par exemple Année › Mois). "
             "L'exemple en bas montre tout de suite le résultat avec une vraie photo imaginaire.\n\n"
             "Tu peux aussi cocher toi-même : Année, Mois, Jour, Lieu (la ville trouvée avec le GPS de la photo), Appareil photo.\n"
             "« Un dossier par niveau » : 2026 › 11-novembre › … « Un seul dossier » : tout dans un seul nom de dossier.\n\n"
             "Si tu ne veux pas de dossiers, décoche « Ranger dans des dossiers ».",
             "Here you decide how the photos are arranged in the destination folder.\n\n"
             "Easiest: click one of the “Quick presets” (for example Year › Month). "
             "The example below instantly shows the result with an imaginary photo.\n\n"
             "You can also tick things yourself: Year, Month, Day, Place (the town found with the photo’s GPS), Camera.\n"
             "“One folder per level”: 2026 › 11-November › … “One single folder”: everything in one folder name.\n\n"
             "If you do not want folders, untick “Sort into folders”."),
    P_NAME: ("Page 4 — Les noms des fichiers", "Page 4 — File names",
             "Si tu veux que les photos portent un nom clair (par exemple 2026-11-14_14h30_Pattaya.jpg), coche « Renommer les fichiers » "
             "puis choisis ce qui doit apparaître dans le nom : date, heure, lieu, appareil…\n\n"
             "L'exemple en bas se met à jour à chaque case cochée.\n\n"
             "Si tu ne veux PAS changer les noms, laisse « Renommer les fichiers » décoché : les noms d'origine sont gardés.\n"
             "Le rangement dans les dossiers utilise toujours la vraie date de la photo, quel que soit le nouveau nom.",
             "If you want photos to have a clear name (for example 2026-11-14_14h30_Pattaya.jpg), tick “Rename the files” "
             "then choose what should appear in the name: date, time, place, camera…\n\n"
             "The example below updates with every box you tick.\n\n"
             "If you do NOT want to change names, leave “Rename the files” unticked: the original names are kept.\n"
             "Sorting into folders always uses the real date of the photo, whatever the new name."),
    P_OPT: ("Page 5 — Options et précautions", "Page 5 — Options and safety",
            "Les réglages conseillés sont déjà cochés : tu peux cliquer directement sur « Suivant ».\n\n"
            "• Types de fichiers : photos normales, RAW (Fuji RAF, Canon CR2…), vidéos.\n"
            "• Fichiers associés (.xmp, .aae, .thm) : petits fichiers qui accompagnent une photo, ils suivent la photo.\n"
            "• RAW + JPEG ensemble : la photo RAW et sa version JPEG gardent le même nom.\n"
            "• Si le nom existe déjà : ajouter -1, -2… ou ne pas copier.\n"
            "• Vérifier chaque copie : plus lent mais plus sûr.\n"
            "• Entre deux dates : ne ranger que les photos d'une période (écris AAAA-MM-JJ).\n"
            "• « Annuler le dernier rangement » remet en place les photos du dernier DÉPLACEMENT.",
            "The recommended settings are already ticked: you can click “Next” straight away.\n\n"
            "• File types: normal photos, RAW (Fuji RAF, Canon CR2…), videos.\n"
            "• Associated files (.xmp, .aae, .thm): small files that go with a photo, they follow it.\n"
            "• RAW + JPEG together: the RAW photo and its JPEG keep the same name.\n"
            "• If the name already exists: add -1, -2… or do not copy.\n"
            "• Check every copy: slower but safer.\n"
            "• Between two dates: only sort photos from a period (write YYYY-MM-DD).\n"
            "• “Undo the last sorting” puts back the photos of the last MOVE."),
    P_CHK: ("Page 6 — Vérifier et lancer", "Page 6 — Check and start",
            "Cette page résume tout ce que tu as choisi.\n\n"
            "• « Voir l'aperçu » : le logiciel prépare la liste de ce qui serait fait, sans toucher à aucune photo. "
            "Tu vois chaque photo avec son nouvel emplacement.\n"
            "• « LANCER » : le rangement commence. Une barre de progression, un sablier et le temps restant te montrent l'avancement. "
            "Le bouton STOP arrête proprement.\n\n"
            "À la fin : un grand bandeau vert « TERMINÉ », un son, et une fenêtre de résultat détaillé.",
            "This page sums up everything you chose.\n\n"
            "• “See the preview”: the software prepares the list of what would be done, without touching any photo. "
            "You see each photo with its new location.\n"
            "• “START”: the sorting begins. A progress bar, an hourglass and the remaining time show the progress. "
            "The STOP button stops cleanly.\n\n"
            "At the end: a big green “FINISHED” banner, a sound, and a detailed result window."),
    P_RUN: ("Page 7 — Le rangement", "Page 7 — The sorting",
            "Pendant le travail tu vois : le sablier (le sable passe du rouge au vert), la grande barre bleue, le temps écoulé et le temps restant.\n\n"
            "Tu peux cliquer sur STOP à tout moment : le logiciel s'arrête proprement, les photos déjà rangées restent rangées.\n\n"
            "À la fin, le bandeau vert « TERMINÉ » apparaît, avec le résultat détaillé : combien de photos, d'où, vers où, "
            "combien de doublons ignorés, et les éventuelles erreurs. Un fichier « journal » (CSV) est enregistré dans le dossier d'arrivée.",
            "While working you see: the hourglass (the sand goes from red to green), the big blue bar, the elapsed time and the remaining time.\n\n"
            "You can click STOP at any time: the software stops cleanly, photos already sorted stay sorted.\n\n"
            "At the end the green “FINISHED” banner appears with the detailed result: how many photos, from where, to where, "
            "how many duplicates were skipped, and any errors. A “journal” file (CSV) is saved in the destination folder."),
}

GLOSS = [
    ("EXIF", "EXIF", "Les informations cachées dans une photo : date et heure de prise de vue, appareil, parfois le lieu.",
     "The hidden information inside a photo: date and time it was taken, camera, sometimes the place."),
    ("GPS", "GPS", "Les coordonnées du lieu où la photo a été prise. Le logiciel s'en sert pour trouver le nom de la ville (internet nécessaire).",
     "The coordinates of where the photo was taken. The software uses them to find the town name (internet needed)."),
    ("RAW", "RAW", "Le fichier brut de l'appareil (par exemple .RAF chez Fuji). Plus lourd qu'un JPEG, il garde toute la qualité.",
     "The camera’s raw file (for example .RAF on Fuji). Heavier than a JPEG, it keeps full quality."),
    ("Doublon", "Duplicate", "Une photo qui existe déjà à l'arrivée avec exactement le même contenu : elle n'est pas recopiée une deuxième fois.",
     "A photo that already exists at the destination with exactly the same content: it is not copied a second time."),
    ("Vérification (SHA-1)", "Check (SHA-1)", "Une « empreinte » qui prouve que la copie est identique à l'original, octet par octet.",
     "A “fingerprint” that proves the copy is identical to the original, byte for byte."),
    ("Journal", "Journal", "Un fichier tableau (CSV) qui note chaque photo traitée, d'où elle vient et où elle est allée.",
     "A table file (CSV) that records each photo processed, where it came from and where it went."),
    ("Fichiers associés", "Associated files", "Petits fichiers .xmp, .aae, .thm qui accompagnent une photo (retouches, miniature). Ils suivent leur photo.",
     "Small .xmp, .aae, .thm files that go with a photo (edits, thumbnail). They follow their photo."),
]


class App(tk.Tk if tk else object):
    def __init__(self):
        super().__init__()
        self.cfg = charger_cfg()
        try:
            h_log = self.winfo_screenheight() * (96.0 / 72.0) / float(self.tk.call("tk", "scaling"))
        except Exception:
            h_log = 1000
        ECH_F[0] = 1.0 if h_log >= 900 else (0.85 if h_log >= 780 else 0.74)
        _LANG[0] = self.cfg.get("lang", "fr") if self.cfg.get("lang") in CODES else "fr"
        self.title(APP_NAME + " — JM.DARGERE")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        lg, ha = min(1100, sw - 40), min(780, sh - 100)
        self.geometry("%dx%d+%d+10" % (lg, ha, max(0, (sw - lg) // 2)))
        self.minsize(min(900, lg), min(620, ha))
        try:
            self.state("zoomed")
        except Exception:
            pass
        self.configure(bg=DARK)
        self.q = queue.Queue()
        self.stop = threading.Event()
        self.run = False
        self.page = P_ACC
        self.vu = {P_ACC}
        self.plan = []
        self.ex = {}
        self.t0 = time.time()
        self.fin_t = 0
        self.f_cur = 0.0
        self.k_sab = 0.66
        self.auto = False
        self.compte = {"src": None}
        self.dernier = None
        self._vars()
        self._style()
        self._construire()
        self.protocol("WM_DELETE_WINDOW", self._quitter)
        self.after(80, self._pompe)

    # ---- variables
    def _vars(self):
        self.v = {}
        sauv = self.cfg.get("v", {})
        for k, d in DEFAUTS.items():
            val = sauv.get(k, d)
            if k == "mlang" and k not in sauv:
                val = _LANG[0]
            if isinstance(d, bool):
                var = tk.BooleanVar(value=bool(val))
            elif isinstance(d, int):
                var = tk.IntVar(value=int(val))
            else:
                var = tk.StringVar(value=str(val))
            self.v[k] = var
            var.trace_add("write", lambda *a: self._maj_ex())

    def opts(self):
        return {k: v.get() for k, v in self.v.items()}

    def _style(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("Treeview", background="#222", fieldbackground="#222", foreground=FG,
                     rowheight=F(24), font=("Segoe UI", F(11)))
        st.configure("Treeview.Heading", font=("Segoe UI", F(11), "bold"))
        st.configure("Big.Horizontal.TProgressbar", troughcolor="#333", background="#1976d2", thickness=F(30))
        st.configure("Fin.Horizontal.TProgressbar", troughcolor="#333", background=VERT, thickness=F(30))

    # ---- petits constructeurs
    def chk(self, parent, texte, key, **kw):
        return tk.Checkbutton(parent, text=texte, variable=self.v[key], bg=DARK, fg=FG,
                              selectcolor="#333", activebackground=DARK, activeforeground=FG,
                              font=("Segoe UI", F(13)), anchor="w", **kw)

    def radio(self, parent, texte, key, valeur):
        return tk.Radiobutton(parent, text=texte, variable=self.v[key], value=valeur, bg=DARK, fg=FG,
                              selectcolor="#333", activebackground=DARK, activeforeground=FG,
                              font=("Segoe UI", F(13)), anchor="w")

    def lab(self, parent, texte, taille=12, gras=False, fg=FG, **kw):
        return tk.Label(parent, text=texte, bg=kw.pop("bg", DARK), fg=fg,
                        font=("Segoe UI", F(taille), "bold" if gras else "normal"), **kw)

    def para(self, parent, texte, taille=13, fg="#CFD8DC", bg=DARK, **kw):
        lb = tk.Label(parent, text=texte, bg=bg, fg=fg, font=("Segoe UI", F(taille)), justify="left",
                      anchor="w", wraplength=700, **kw)
        lb.bind("<Configure>", lambda e, w=lb: w.config(wraplength=max(200, e.width - 8)))
        return lb

    def combo(self, parent, key, valeurs, largeur=24):
        cb = ttk.Combobox(parent, values=valeurs, state="readonly", width=largeur, font=("Segoe UI", F(12)))
        cb.current(min(max(self.v[key].get(), 0), len(valeurs) - 1))
        cb.bind("<<ComboboxSelected>>", lambda e: self.v[key].set(cb.current()))
        return cb

    def bouton(self, parent, texte, couleur, cmd, taille=14, **kw):
        return tk.Button(parent, text=texte, bg=couleur, fg="white", activebackground=couleur,
                         activeforeground="white", relief="flat", font=("Segoe UI", F(taille), "bold"),
                         cursor="hand2", command=cmd, **kw)

    def encadre(self, parent, titre, couleur="#80DEEA"):
        f = tk.Frame(parent, bg="#242b30", highlightbackground="#37474F", highlightthickness=1)
        if titre:
            tk.Label(f, text=titre, bg="#242b30", fg=couleur, font=("Segoe UI", F(13), "bold"),
                     anchor="w").pack(fill="x", padx=12, pady=(8, 2))
        return f

    # ---- construction générale
    def _construire(self):
        for w in self.winfo_children():
            w.destroy()
        self.ex = {}
        self._entete()
        self.barre_etapes = tk.Frame(self, bg=DARK)
        self.barre_etapes.pack(fill="x", padx=12, pady=(8, 0))
        self._pied()
        self.zone = tk.Frame(self, bg=DARK)
        self.zone.pack(fill="both", expand=True, padx=14, pady=6)
        self.pages = [tk.Frame(self.zone, bg=DARK) for _ in range(8)]
        self._p_accueil(self.pages[P_ACC])
        self._p_source(self.pages[P_SRC])
        self._p_dest(self.pages[P_DST])
        self._p_dossiers(self.pages[P_FOLD])
        self._p_noms(self.pages[P_NAME])
        self._p_options(self.pages[P_OPT])
        self._p_verif(self.pages[P_CHK])
        self._p_run(self.pages[P_RUN])
        self._montre(self.page)
        self._maj_ex()

    def _entete(self):
        h = tk.Frame(self, bg=BARRE)
        h.pack(fill="x")
        g = tk.Frame(h, bg=BARRE)
        g.pack(side="left", padx=14, pady=6)
        tk.Label(g, text="📸 " + APP_NAME, bg=BARRE, fg="white", font=("Segoe UI", F(22), "bold")).pack(anchor="w")
        tk.Label(g, text=t("par") + " JM.DARGERE", bg=BARRE, fg="#B0BEC5",
                 font=("Segoe UI", F(11), "bold")).pack(anchor="w", padx=(42, 0))
        ig = tk.Label(g, text="@jean_michel_dargere", bg=BARRE, fg="#FFCC80", cursor="hand2",
                      font=("Segoe UI", F(11), "underline"))
        ig.pack(anchor="w", padx=(42, 0))
        ig.bind("<Button-1>", lambda e: webbrowser.open(INSTAGRAM))
        c = tk.Frame(g, bg=BARRE)
        c.pack(anchor="w", padx=(42, 0))
        tk.Label(c, text="📞 %s %s · " % (t("Tél"), TEL), bg=BARRE, fg="#B0BEC5", font=("Segoe UI", F(11))).pack(side="left")
        ml = tk.Label(c, text="✉ " + MAIL, bg=BARRE, fg="#FFCC80", cursor="hand2", font=("Segoe UI", F(11), "underline"))
        ml.pack(side="left")
        ml.bind("<Button-1>", lambda e: webbrowser.open("mailto:" + MAIL))
        r = tk.Frame(h, bg=BARRE)
        r.pack(side="right", padx=12)
        mb = tk.Menubutton(r, text="🌐 " + dict(LANGS)[_LANG[0]], bg="#33444f", fg="white",
                           font=("Segoe UI", F(13), "bold"), relief="flat", padx=12, pady=8)
        menu = tk.Menu(mb, tearoff=0, font=("Segoe UI", F(12)))
        for code, nom in LANGS:
            menu.add_command(label=nom, command=lambda c=code: self._langue(c))
        mb["menu"] = menu
        mb.pack(side="right", padx=4)
        self.bouton(r, "📖 " + L("Mode d'emploi (PDF)", "User guide (PDF)"), "#5D4037", self._pdf, 12,
                    padx=10, pady=8).pack(side="right", padx=4)
        self.bouton(r, "❓ " + L("Aide", "Help"), "#F9A825", self._aide, 14, padx=14, pady=8).pack(side="right", padx=4)

    def _langue(self, code):
        if self.run or code == _LANG[0]:
            return
        _LANG[0] = code
        self.cfg["lang"] = code
        sauver_cfg(self.cfg)
        self._construire()

    # ---- barre des étapes + pied de page (précédent / suivant)
    def _barre(self):
        for w in self.barre_etapes.winfo_children():
            w.destroy()
        if self.page == P_ACC:
            return
        for i in range(1, 8):
            nom = NOMS_P[i]
            txt = "%s %d · %s" % (nom[0], i, L(nom[1], nom[2]))
            actif = i == self.page
            accessible = (i in self.vu) and not self.run and i != P_RUN
            bt = tk.Button(self.barre_etapes, text=txt, relief="flat", font=("Segoe UI", F(11), "bold"),
                           bg=COUL_P[i] if (actif or i in self.vu) else "#3a3f44",
                           fg="white" if (actif or i in self.vu) else "#90A4AE",
                           activebackground=COUL_P[i], activeforeground="white",
                           highlightthickness=4, highlightbackground=JAUNE if actif else DARK,
                           pady=F(6), cursor="hand2" if accessible else "arrow",
                           command=(lambda i=i: self._aller(i)) if accessible else (lambda: None))
            bt.pack(side="left", padx=(0, 6), fill="x", expand=True)

    def _pied(self):
        self.pied = tk.Frame(self, bg=BARRE)
        self.pied.pack(fill="x", side="bottom")
        self.b_prec = self.bouton(self.pied, "◀ " + L("Précédent", "Previous"), "#455A64",
                                  lambda: self._aller(self.page - 1), 15, padx=22, pady=10)
        self.b_prec.pack(side="left", padx=14, pady=8)
        self.b_suiv = self.bouton(self.pied, L("Suivant", "Next") + " ▶", VERT, self._suivant, 17, padx=34, pady=10)
        self.b_suiv.pack(side="right", padx=14, pady=8)
        self.l_indic = tk.Label(self.pied, text="", bg=BARRE, fg="#FFE082", font=("Segoe UI", F(12), "bold"),
                                anchor="e", justify="right", wraplength=500)
        self.l_indic.pack(side="right", padx=10)

    def _valide(self, p):
        """Retourne '' si la page est complète, sinon le message qui dit quoi faire."""
        o = self.opts()
        if p == P_SRC:
            if not o["src"] or not os.path.isdir(o["src"]):
                return L("👆 Choisis d'abord le dossier de tes photos.", "👆 First choose the folder with your photos.")
        elif p == P_DST:
            if not o["dst"]:
                return L("👆 Choisis le dossier d'arrivée.", "👆 Choose the destination folder.")
            a, b = os.path.abspath(o["src"]), os.path.abspath(o["dst"])
            if a == b or b.startswith(a.rstrip("\\/") + os.sep):
                return L("⚠ Le dossier d'arrivée doit être EN DEHORS du dossier des photos.",
                         "⚠ The destination folder must be OUTSIDE the photos folder.")
        elif p == P_OPT:
            if o["usedate"]:
                for v_ in (o["d_from"], o["d_to"]):
                    if v_.strip() and lire_date_option(v_) is None:
                        return t("Date invalide (utilise AAAA-MM-JJ).")
        return ""

    def _suivant(self):
        m = self._valide(self.page)
        if m:
            self.l_indic.config(text=m, fg="#FF8A80")
            return
        self._aller(self.page + 1)

    def _aller(self, i):
        if self.run or i < 0 or i > P_RUN:
            return
        self._montre(i)

    def _montre(self, i):
        self.page = i
        self.vu.add(i)
        for j, p in enumerate(self.pages):
            p.pack_forget()
        self.pages[i].pack(fill="both", expand=True)
        self._barre()
        self._pied_maj()
        if i == P_CHK:
            self._recap()
        self._maj_ex()

    def _pied_maj(self):
        i = self.page
        self.l_indic.config(text="", fg="#FFE082")
        # précédent
        if i in (P_ACC, P_RUN):
            self.b_prec.pack_forget()
        else:
            self.b_prec.pack(side="left", padx=14, pady=8)
        # suivant
        if i in (P_CHK, P_RUN):
            self.b_suiv.pack_forget()
        else:
            self.b_suiv.pack(side="right", padx=14, pady=8)
            self.b_suiv.config(text=(L("Commencer", "Start") if i == P_ACC else L("Suivant", "Next")) + " ▶")
        self.l_indic.pack_forget()
        if i not in (P_CHK, P_RUN):
            self.l_indic.pack(side="right", padx=10)
            m = self._valide(i)
            self.l_indic.config(text=m, fg="#FFE082")

    # ---- titre commun de page
    def _titre(self, p, i, titre, expl):
        b = tk.Frame(p, bg=COUL_P[i])
        b.pack(fill="x")
        tk.Label(b, text=titre, bg=COUL_P[i], fg="white", font=("Segoe UI", F(22), "bold"), anchor="w",
                 padx=14, pady=F(6)).pack(side="left")
        if expl:
            self.para(p, expl, 14, "#ECEFF1").pack(fill="x", pady=(10, 6), padx=4)

    # ---- page 0 : accueil
    def _p_accueil(self, p):
        tk.Label(p, text=L("Bienvenue !", "Welcome!"), bg=DARK, fg="white",
                 font=("Segoe UI", F(30), "bold")).pack(pady=(F(14), 2))
        self.para(p, L("Ce logiciel range tes photos à ta place. Il lit la date de prise de vue de chaque photo, "
                       "puis les met dans des dossiers bien classés (année, mois, jour, lieu…) et peut les renommer. "
                       "Tu n'as rien de compliqué à faire : on y va page après page.",
                       "This software sorts your photos for you. It reads the date each photo was taken, "
                       "then puts them in tidy folders (year, month, day, place…) and can rename them. "
                       "Nothing complicated to do: we go page after page."), 15, "#ECEFF1").pack(fill="x", padx=60, pady=6)
        cartes = tk.Frame(p, bg=DARK)
        cartes.pack(pady=F(10))
        etapes = [("📷", L("1 · Tes photos", "1 · Your photos"), L("Tu choisis le dossier à ranger.", "You choose the folder to sort."), COUL_P[1]),
                  ("📁", L("2 · L'arrivée", "2 · Destination"), L("Tu dis où ranger : copier ou déplacer.", "You say where: copy or move."), COUL_P[2]),
                  ("🗂", L("3 · Les dossiers", "3 · Folders"), L("Année, mois, jour, lieu…", "Year, month, day, place…"), COUL_P[3]),
                  ("✏", L("4 · Les noms", "4 · Names"), L("Tu peux aussi renommer.", "You can also rename."), COUL_P[4]),
                  ("✅", L("5 · Vérifier", "5 · Check"), L("Aperçu, puis LANCER.", "Preview, then START."), COUL_P[6])]
        for ic, tit, sous, col in etapes:
            c = tk.Frame(cartes, bg=col, padx=10, pady=8)
            c.pack(side="left", padx=6, fill="y")
            tk.Label(c, text=ic, bg=col, fg="white", font=("Segoe UI", F(26))).pack()
            tk.Label(c, text=tit, bg=col, fg="white", font=("Segoe UI", F(13), "bold")).pack()
            tk.Label(c, text=sous, bg=col, fg="#ECEFF1", font=("Segoe UI", F(11)), wraplength=F(150),
                     justify="center").pack()
        sec = self.encadre(p, "🛡 " + L("Tes photos sont en sécurité", "Your photos are safe"), "#A5D6A7")
        sec.pack(pady=F(10), padx=60, fill="x")
        self.para(sec, L("• En mode COPIER, tes photos d'origine ne bougent jamais.\n"
                         "• En mode DÉPLACER, l'original n'est effacé qu'après avoir vérifié que la copie est parfaite.\n"
                         "• Tu vois un APERÇU avant de lancer, et tu peux arrêter à tout moment (STOP).\n"
                         "• Un journal est enregistré, et tu peux annuler le dernier déplacement.",
                         "• In COPY mode, your original photos never move.\n"
                         "• In MOVE mode, the original is deleted only after the copy has been checked to be perfect.\n"
                         "• You see a PREVIEW before starting, and you can stop at any time (STOP).\n"
                         "• A journal is saved, and you can undo the last move."), 13, "#ECEFF1", "#242b30").pack(
            fill="x", padx=12, pady=(0, 10))
        self.bouton(p, "▶  " + L("COMMENCER", "START"), VERT, lambda: self._aller(P_SRC), 22, padx=50, pady=12).pack(pady=F(8))
        self.para(p, L("Besoin d'aide ? Le bouton jaune « ❓ Aide » en haut explique chaque page. "
                       "Le bouton « 📖 Mode d'emploi » ouvre le guide illustré en PDF.",
                       "Need help? The yellow “❓ Help” button at the top explains each page. "
                       "The “📖 User guide” button opens the illustrated PDF guide."), 12, "#90A4AE").pack(fill="x", padx=60)

    # ---- page 1 : photos
    def _p_source(self, p):
        self._titre(p, P_SRC, "📷 " + L("Où sont tes photos ?", "Where are your photos?"),
                    L("Choisis le dossier qui contient les photos à ranger (carte mémoire, disque, dossier du PC…). "
                      "Rien n'est modifié à cette étape : tu choisis seulement.",
                      "Choose the folder that contains the photos to sort (memory card, disk, PC folder…). "
                      "Nothing is modified at this step: you only choose."))
        o = self.encadre(p, L("Avant de choisir", "Before choosing"))
        o.pack(fill="x", pady=4)
        self.chk(o, L("Aussi les sous-dossiers (conseillé)", "Also sub-folders (recommended)"), "sub").pack(anchor="w", padx=14)
        self.chk(o, L("Aussi les vidéos", "Also videos"), "videos").pack(anchor="w", padx=14, pady=(0, 8))
        f = tk.Frame(p, bg=DARK)
        f.pack(fill="x", pady=(10, 2))
        self.bouton(f, "📂  " + L("Choisir le dossier des photos", "Choose the photos folder"), COUL_P[1],
                    lambda: self._parcourir("src"), 18, padx=26, pady=12).pack(side="left")
        tk.Entry(f, textvariable=self.v["src"], font=("Segoe UI", F(12)), bg="#2a2a2a", fg=FG,
                 insertbackground=FG, relief="flat").pack(side="left", fill="x", expand=True, ipady=8, padx=(12, 0))
        self.ex["compte"] = tk.Label(p, text="", bg=DARK, fg="#A5D6A7", font=("Segoe UI", F(16), "bold"),
                                     anchor="w", justify="left", wraplength=900)
        self.ex["compte"].pack(fill="x", pady=(16, 0), padx=4)
        self.v["src"].trace_add("write", lambda *a: self._src_change())

    def _parcourir(self, key):
        d = filedialog.askdirectory(initialdir=self.v[key].get() or None)
        if d:
            self.auto = True
            self.v[key].set(os.path.normpath(d))
            self.after(60, self._auto_suite)

    def _src_change(self):
        try:
            self._pied_maj()
        except tk.TclError:
            return
        src = self.v["src"].get()
        self.compte = {"src": src}
        if "compte" not in self.ex:
            return
        if src and os.path.isdir(src):
            self.ex["compte"].config(text="⏳ " + L("Je compte les photos…", "Counting the photos…"), fg="#FFE082")
            sub = bool(self.v["sub"].get())
            threading.Thread(target=self._compter, args=(src, sub), daemon=True).start()
        else:
            self.ex["compte"].config(text="")

    def _compter(self, src, sub):
        n = {"p": 0, "r": 0, "v": 0}
        vus = 0
        t0 = time.time()
        try:
            for racine, dirs, fichiers in os.walk(src):
                for f in fichiers:
                    e = os.path.splitext(f)[1].lower()
                    if e in EXT_IMG:
                        n["p"] += 1
                    elif e in EXT_RAW:
                        n["r"] += 1
                    elif e in EXT_VIDEOS:
                        n["v"] += 1
                    vus += 1
                if not sub:
                    break
                if time.time() - t0 > 20 or vus > 400000:
                    break
        except Exception:
            pass
        self.q.put(("compte", src, n))

    def _auto_suite(self):
        """Après le choix d'un dossier avec le bouton : on passe tout seul à la page suivante si tout est bon."""
        if not self.auto:
            return
        self.auto = False
        if self.page in (P_SRC, P_DST) and not self._valide(self.page):
            if self.page == P_SRC:
                self.after(1400, lambda: self.page == P_SRC and not self._valide(P_SRC) and self._aller(P_DST))
            else:
                self.after(900, lambda: self.page == P_DST and not self._valide(P_DST) and self._aller(P_FOLD))

    # ---- page 2 : arrivée
    def _p_dest(self, p):
        self._titre(p, P_DST, "📁 " + L("Où les ranger ?", "Where to put them?"),
                    L("D'abord choisis ce qui arrive à tes photos d'origine, puis le dossier d'arrivée.",
                      "First choose what happens to your original photos, then the destination folder."))
        m = tk.Frame(p, bg=DARK)
        m.pack(fill="x", pady=4)
        for val, tit, sous, col in (
                ("copy", "📋 " + L("COPIER (conseillé)", "COPY (recommended)"),
                 L("Tes photos d'origine restent en place. Le logiciel en fait des copies bien rangées.",
                   "Your original photos stay in place. The software makes tidy copies."), "#2e7d32"),
                ("move", "✂ " + L("DÉPLACER", "MOVE"),
                 L("Les photos quittent leur dossier. L'original n'est effacé qu'après vérification de la copie.",
                   "The photos leave their folder. The original is deleted only after the copy is verified."), "#e37400")):
            c = tk.Frame(m, bg="#242b30", highlightthickness=3,
                         highlightbackground=col if self.v["mode"].get() == val else "#242b30")
            c.pack(side="left", fill="both", expand=True, padx=6)
            c._val = val
            rb = tk.Radiobutton(c, text=tit, variable=self.v["mode"], value=val, bg="#242b30", fg="white",
                                selectcolor="#333", activebackground="#242b30", activeforeground="white",
                                font=("Segoe UI", F(16), "bold"), anchor="w",
                                command=self._maj_mode)
            rb.pack(fill="x", padx=10, pady=(8, 0))
            self.para(c, sous, 12, "#CFD8DC", "#242b30").pack(fill="x", padx=34, pady=(0, 10))
            for w in (c,):
                w.bind("<Button-1>", lambda e, v=val: (self.v["mode"].set(v), self._maj_mode()))
            self.ex.setdefault("cartes", []).append((c, col, val))
        f = tk.Frame(p, bg=DARK)
        f.pack(fill="x", pady=(18, 2))
        self.bouton(f, "📂  " + L("Choisir le dossier d'arrivée", "Choose the destination folder"), COUL_P[2],
                    lambda: self._parcourir("dst"), 18, padx=26, pady=12).pack(side="left")
        tk.Entry(f, textvariable=self.v["dst"], font=("Segoe UI", F(12)), bg="#2a2a2a", fg=FG,
                 insertbackground=FG, relief="flat").pack(side="left", fill="x", expand=True, ipady=8, padx=(12, 0))
        self.para(p, L("Astuce : dans la fenêtre de choix, le bouton « Créer un nouveau dossier » te permet de créer "
                       "un dossier d'arrivée tout neuf (par exemple « Photos rangées »).",
                       "Tip: in the choice window, the “Make new folder” button lets you create a brand-new "
                       "destination folder (for example “Sorted photos”)."), 12, "#90A4AE").pack(fill="x", pady=(12, 0))
        self.v["dst"].trace_add("write", lambda *a: self._dst_change())

    def _maj_mode(self):
        for c, col, val in self.ex.get("cartes", []):
            try:
                c.config(highlightbackground=col if self.v["mode"].get() == val else "#242b30")
            except tk.TclError:
                pass

    def _dst_change(self):
        try:
            self._pied_maj()
        except tk.TclError:
            pass

    # ---- page 3 : dossiers
    def _ligne_fmt(self, parent, texte, ck, fk, fn):
        f = tk.Frame(parent, bg=DARK)
        f.pack(fill="x", pady=2)
        c = self.chk(f, texte, ck, width=18)
        c.pack(side="left")
        if fk:
            valeurs = fn(ECH["dt"], self.v["mlang"].get())
            self.combo(f, fk, valeurs).pack(side="left", padx=8)

    def _p_dossiers(self, p):
        self._titre(p, P_FOLD, "🗂 " + L("Comment ranger dans les dossiers ?", "How to arrange the folders?"),
                    L("Le plus simple : clique sur un modèle rapide. L'exemple en bas te montre le résultat tout de suite.",
                      "Easiest: click a quick preset. The example at the bottom shows the result right away."))
        self.chk(p, t("Ranger dans des dossiers"), "fold").pack(anchor="w", pady=(0, 4))
        q = tk.Frame(p, bg=DARK)
        q.pack(anchor="w", padx=4, pady=(2, 0))
        self.lab(q, t("Modèles rapides"), 12, True, fg="#80DEEA").pack(side="left", padx=(0, 8))
        A, M, J, Lg = t("Année"), t("Mois"), t("Jour"), t("Lieu (GPS)")
        for lib, (y, m_, d_, l_) in (
                (A, (1, 0, 0, 0)), (A + " › " + M, (1, 1, 0, 0)), (A + " › " + M + " › " + J, (1, 1, 1, 0)),
                (A + " › " + J, (1, 0, 1, 0)), (A + " › " + Lg, (1, 0, 0, 1)), (M, (0, 1, 0, 0))):
            tk.Button(q, text=lib, bg=COUL_P[3], fg="white", relief="flat", font=("Segoe UI", F(11), "bold"),
                      padx=8, pady=5, cursor="hand2",
                      command=lambda v=(y, m_, d_, l_): self._modele(v)).pack(side="left", padx=2)
        z = tk.Frame(p, bg=DARK)
        z.pack(fill="x", pady=6)
        a = tk.Frame(z, bg=DARK)
        a.pack(side="left", anchor="n", padx=(0, 20))
        self._ligne_fmt(a, t("Année"), "f_year", "fy", l_annee)
        self._ligne_fmt(a, t("Mois"), "f_month", "fm", l_mois)
        self._ligne_fmt(a, t("Jour"), "f_day", "fd", l_jour)
        self._ligne_fmt(a, t("Lieu (GPS)"), "f_place", None, None)
        self._ligne_fmt(a, t("Appareil photo"), "f_cam", None, None)
        b = tk.Frame(z, bg=DARK)
        b.pack(side="left", anchor="n")
        self.radio(b, t("Un dossier par niveau"), "niv", "niveau").pack(anchor="w")
        self.radio(b, t("Un seul dossier"), "niv", "un").pack(anchor="w")
        self.chk(b, t("Lieu en premier (avant l'année)"), "place_first").pack(anchor="w", pady=(6, 0))
        m = tk.Frame(b, bg=DARK)
        m.pack(anchor="w", pady=(6, 0))
        self.lab(m, t("Langue des noms de mois"), 12).pack(side="left")
        cb = ttk.Combobox(m, values=[n for _c, n in LANGS], state="readonly", width=16, font=("Segoe UI", F(12)))
        cb.current(CODES.index(self.v["mlang"].get()) if self.v["mlang"].get() in CODES else 0)
        cb.bind("<<ComboboxSelected>>", lambda e: (self.v["mlang"].set(CODES[cb.current()]), self._reconstruire()))
        cb.pack(side="left", padx=8)
        self.ex["dossier"] = tk.Label(p, text="", bg="#222", fg="#80DEEA", font=("Consolas", F(14)), anchor="w",
                                      justify="left", padx=10, pady=10)
        self.ex["dossier"].pack(fill="x", pady=(10, 0), padx=4)
        self.para(p, t("Le rangement utilise la vraie date de la photo, quel que soit le nouveau nom."), 11,
                  "#90A4AE").pack(fill="x", pady=(8, 0))

    def _modele(self, v):
        self.v["fold"].set(True)
        for k, x in zip(("f_year", "f_month", "f_day", "f_place"), v):
            self.v[k].set(bool(x))

    def _reconstruire(self):
        self.after(10, self._construire)

    # ---- page 4 : noms
    def _p_noms(self, p):
        self._titre(p, P_NAME, "✏ " + L("Faut-il renommer les photos ?", "Rename the photos?"),
                    L("Si tu ne veux pas changer les noms, laisse tout décoché et clique sur « Suivant ». "
                      "Sinon coche ce qui doit apparaître dans le nom.",
                      "If you do not want to change names, leave everything unticked and click “Next”. "
                      "Otherwise tick what should appear in the name."))
        self.chk(p, t("Renommer les fichiers"), "rename").pack(anchor="w", pady=(0, 4))
        g = tk.Frame(p, bg=DARK)
        g.pack(anchor="w", padx=28, pady=2)
        self._ligne_fmt(g, t("Date"), "n_date", "fdate", l_date)
        self._ligne_fmt(g, t("Heure"), "n_time", "ftime", l_heure)
        self._ligne_fmt(g, t("Lieu (GPS)"), "n_place", None, None)
        self._ligne_fmt(g, t("Coordonnées GPS"), "n_coord", None, None)
        self._ligne_fmt(g, t("Appareil photo"), "n_cam", None, None)
        self._ligne_fmt(g, t("Nom d'origine"), "n_orig", None, None)
        self._ligne_fmt(g, t("Numéro (001, 002…)"), "n_num", None, None)
        s = tk.Frame(g, bg=DARK)
        s.pack(anchor="w", pady=4)
        self.lab(s, t("Séparateur"), 12).pack(side="left")
        self.combo(s, "sep", ["_", "-", "␣", t("aucun")], 10).pack(side="left", padx=8)
        self.chk(g, t("Extension en minuscules (.jpg)"), "lower").pack(anchor="w")
        self.ex["nom"] = tk.Label(p, text="", bg="#222", fg="#FFE082", font=("Consolas", F(14)), anchor="w",
                                  justify="left", padx=10, pady=10)
        self.ex["nom"].pack(fill="x", pady=(10, 0), padx=4)

    # ---- page 5 : options
    def _p_options(self, p):
        self._titre(p, P_OPT, "⚙ " + L("Options et précautions", "Options and safety"),
                    L("Les réglages conseillés sont déjà cochés : tu peux cliquer directement sur « Suivant ».",
                      "The recommended settings are already ticked: you can click “Next” straight away."))
        g = tk.Frame(p, bg=DARK)
        g.pack(fill="both", expand=True)
        a = self.encadre(g, "🗃 " + L("Quoi ranger", "What to sort"))
        a.pack(side="left", anchor="n", fill="both", expand=True, padx=(0, 8))
        b = self.encadre(g, "🛡 " + L("Sécurité et fin", "Safety and end"), "#A5D6A7")
        b.pack(side="left", anchor="n", fill="both", expand=True)

        def pad(w, **kw):
            w.pack(anchor="w", padx=14, **kw)
        pad(self.chk(a, t("Photos (JPG, HEIC, PNG, WebP…)"), "t_photo"))
        pad(self.chk(a, t("RAW (RAF, DNG, NEF, CR2, ARW…)"), "t_raw"))
        pad(self.chk(a, t("Aussi les vidéos"), "videos"))
        pad(self.chk(a, t("Emmener les fichiers associés (.xmp, .aae, .thm…)"), "sidecars"), pady=(6, 0))
        pad(self.chk(a, t("Garder RAW + JPEG ensemble sous le même nom"), "pair"))
        self.lab(a, t("Si le nom existe déjà avec un contenu différent"), 12, True, fg="#80DEEA").pack(anchor="w", padx=14, pady=(8, 0))
        pad(self.radio(a, t("Ajouter -1, -2…"), "collide", 0))
        pad(self.radio(a, t("Ne pas copier"), "collide", 1))
        self.lab(a, t("Détail du lieu"), 12, True, fg="#80DEEA").pack(anchor="w", padx=14, pady=(8, 0))
        pad(self.radio(a, t("Ville + pays"), "pdetail", 0))
        pad(self.radio(a, t("Ville seulement"), "pdetail", 1))
        pad(self.radio(a, t("Pays seulement"), "pdetail", 2))
        pad(self.chk(b, t("Vérifier chaque copie (plus lent, plus sûr)"), "verify"), pady=(6, 0))
        pad(self.chk(b, t("Mettre la date du fichier = date de prise de vue"), "usedate_fichier"))
        pad(self.chk(b, t("Supprimer les dossiers vides du dossier d'origine après déplacement"), "rmempty"))
        pad(self.chk(b, t("Ouvrir le dossier d'arrivée à la fin"), "openend"))
        pad(self.chk(b, t("Seulement les photos entre deux dates"), "usedate"), pady=(8, 0))
        r = tk.Frame(b, bg="#242b30")
        r.pack(anchor="w", padx=40)
        for lib, k in ((t("du"), "d_from"), (t("au"), "d_to")):
            tk.Label(r, text=lib, bg="#242b30", fg=FG, font=("Segoe UI", F(12))).pack(side="left")
            tk.Entry(r, textvariable=self.v[k], width=12, font=("Segoe UI", F(12)), bg="#2a2a2a", fg=FG,
                     insertbackground=FG, relief="flat").pack(side="left", padx=(6, 12), ipady=4)
        tk.Label(b, text=t("(AAAA-MM-JJ)"), bg="#242b30", fg="#90A4AE", font=("Segoe UI", F(11))).pack(anchor="w", padx=40)
        self.bouton(b, "↩ " + t("Annuler le dernier rangement"), "#6d4c41", self._annuler, 13,
                    padx=14, pady=8).pack(anchor="w", padx=14, pady=(14, 10))
        for k in ("d_from", "d_to", "usedate"):
            self.v[k].trace_add("write", lambda *a: self._pied_safe())

    def _pied_safe(self):
        try:
            self._pied_maj()
        except tk.TclError:
            pass

    def _annuler(self):
        if self.run:
            return
        j = self.cfg.get("dernier_journal", "")
        res = None
        if j and os.path.isfile(j):
            try:
                res = annuler_journal(j)
            except OSError:
                res = None
        if res is None:
            messagebox.showinfo(APP_NAME, t("Rien à annuler : le dernier rangement était une copie, tes originaux n'ont pas bougé."))
            return
        self.cfg["dernier_journal"] = ""
        sauver_cfg(self.cfg)
        messagebox.showinfo(APP_NAME, t("{0} fichiers remis à leur place · {1} erreurs", res[0], res[1]))

    # ---- page 6 : vérifier et lancer
    def _p_verif(self, p):
        self._titre(p, P_CHK, "✅ " + L("Vérifie, puis lance", "Check, then start"),
                    L("Voici le résumé de tes choix. Si tout est bon, clique sur LANCER. "
                      "Pour être tranquille, regarde d'abord l'aperçu : il ne touche à aucune photo.",
                      "Here is the summary of your choices. If everything is right, click START. "
                      "To be at ease, look at the preview first: it touches no photo."))
        self.cadre_recap = tk.Frame(p, bg="#242b30", highlightbackground="#37474F", highlightthickness=1)
        self.cadre_recap.pack(fill="x", pady=6)
        r = tk.Frame(p, bg=DARK)
        r.pack(fill="x", pady=(12, 0))
        self.bouton(r, "🔍  " + L("Voir l'aperçu (rien n'est touché)", "See the preview (nothing is touched)"),
                    "#455A64", lambda: self._demarre(False), 16, padx=22, pady=14).pack(side="left", padx=(0, 12))
        self.bouton(r, "▶  " + L("LANCER LE RANGEMENT", "START SORTING"), VERT, lambda: self._demarre(True),
                    22, padx=36, pady=14).pack(side="left")

    def _recap(self):
        for w in self.cadre_recap.winfo_children():
            w.destroy()
        o = self.opts()
        e = ECH
        try:
            rel = dossier_relatif(e["dt"], e["lieu"], e["cam"], o)
            chemin = os.path.join(rel, e["nom"]) if rel else e["nom"]
            nf = nom_fichier(e["nom"], e["dt"], e["lieu"], e["gps"], e["cam"], o, 1)
        except Exception:
            chemin, nf = "", ""
        cp = self.compte.get("n")
        nb = ""
        if cp:
            nb = "  (%d %s, %d RAW, %d %s)" % (cp["p"], t("Photos").lower(), cp["r"], cp["v"], L("vidéos", "videos"))
        lignes = [
            ("📷", L("Photos à ranger", "Photos to sort"), o["src"] + nb, COUL_P[1]),
            ("📁", L("Dossier d'arrivée", "Destination folder"), o["dst"], COUL_P[2]),
            ("📋" if o["mode"] == "copy" else "✂", L("Ce qui arrive aux originaux", "What happens to originals"),
             L("COPIER — les originaux ne bougent pas", "COPY — originals do not move") if o["mode"] == "copy" else
             L("DÉPLACER — effacés seulement après vérification", "MOVE — deleted only after verification"),
             "#2e7d32" if o["mode"] == "copy" else "#e37400"),
            ("🗂", L("Dossiers", "Folders"),
             (L("Exemple : ", "Example: ") + chemin) if o["fold"] else L("Pas de dossiers : tout à plat", "No folders: everything flat"),
             COUL_P[3]),
            ("✏", L("Noms", "Names"),
             (L("Exemple : ", "Example: ") + e["nom"] + " → " + nf) if o["rename"] else L("Noms d'origine conservés", "Original names kept"),
             COUL_P[4]),
            ("⚙", L("Précautions", "Safety"),
             ", ".join([x for x in (
                 L("vérification de chaque copie", "every copy checked") if o["verify"] else "",
                 L("sous-dossiers inclus", "sub-folders included") if o["sub"] else "",
                 L("vidéos incluses", "videos included") if o["videos"] else "",
                 L("fichiers associés suivent", "associated files follow") if o["sidecars"] else "",
                 L("période limitée", "limited period") if o["usedate"] else "") if x]) or "—",
             COUL_P[5]),
        ]
        for ic, tit, val, col in lignes:
            f = tk.Frame(self.cadre_recap, bg="#242b30")
            f.pack(fill="x", padx=8, pady=3)
            tk.Label(f, text=ic + " " + tit, bg=col, fg="white", font=("Segoe UI", F(12), "bold"), width=28,
                     anchor="w", padx=8, pady=4).pack(side="left")
            self.para(f, val, 13, "#ECEFF1", "#242b30").pack(side="left", fill="x", expand=True, padx=10)

    # ---- page 7 : rangement / résultat
    def _p_run(self, p):
        self.banniere = tk.Label(p, text="", bg=VERT, fg="white", font=("Segoe UI", F(34), "bold"), pady=6)
        h = tk.Frame(p, bg=DARK)
        self.run_h = h
        h.pack(fill="x", pady=(4, 0))
        self.k_sab = 0.8 * ECH_F[0]
        self.cv = tk.Canvas(h, width=int(150 * self.k_sab), height=int(220 * self.k_sab), bg=DARK, highlightthickness=0)
        self.cv.pack(side="left", padx=(6, 18))
        c = tk.Frame(h, bg=DARK)
        c.pack(side="left", fill="x", expand=True)
        self.statut = tk.Label(c, text="", bg=DARK, fg="white", font=("Segoe UI", F(15), "bold"), anchor="w",
                               justify="left", wraplength=700)
        self.statut.pack(fill="x")
        self.pb = ttk.Progressbar(c, style="Big.Horizontal.TProgressbar", maximum=1000)
        self.pb.pack(fill="x", pady=8)
        hh = tk.Frame(c, bg=DARK)
        hh.pack(fill="x")
        self.l_pc = tk.Label(hh, text="", bg=DARK, fg="white", font=("Consolas", F(26), "bold"), width=6, anchor="w")
        self.l_pc.pack(side="left")
        self.l_ec = tk.Label(hh, text="", bg=DARK, fg="#80DEEA", font=("Consolas", F(16), "bold"), anchor="w")
        self.l_ec.pack(side="left", padx=18)
        self.l_re = tk.Label(hh, text="", bg=DARK, fg="#FFE082", font=("Consolas", F(16), "bold"), anchor="w")
        self.l_re.pack(side="left", padx=18)
        self.b_stop = self.bouton(h, "■ " + t("STOP"), ROUGE, self._stop, 20, padx=26, pady=16, state="disabled")
        self.b_stop.pack(side="right", padx=10)
        self.act = tk.Frame(p, bg=DARK)
        self.act.pack(side="bottom", fill="x", pady=(6, 2))
        self.res = tk.Frame(p, bg=DARK)
        self.res.pack(fill="both", expand=True, pady=(6, 0))
        self.info = tk.Label(self.res, text="", bg=DARK, fg="#B0BEC5", font=("Segoe UI", F(12)), anchor="w")
        self.tree_f = tk.Frame(self.res, bg=DARK)
        self.tree = ttk.Treeview(self.tree_f, columns=("o", "d"), show="headings")
        self.tree.heading("o", text=t("Original"))
        self.tree.heading("d", text=t("Nouvel emplacement"))
        self.tree.column("o", width=420)
        self.tree.column("d", width=520)
        sb = ttk.Scrollbar(self.tree_f, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.txt_f = tk.Frame(self.res, bg=DARK)
        self.txt = tk.Text(self.txt_f, bg="#1f262b", fg="#ECEFF1", font=("Consolas", F(12)), wrap="word",
                           relief="flat", padx=12, pady=8, height=8)
        sb2 = ttk.Scrollbar(self.txt_f, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb2.set)
        self.txt.pack(side="left", fill="both", expand=True)
        sb2.pack(side="right", fill="y")
        self.txt.tag_configure("t", foreground="#80DEEA", font=("Consolas", F(12), "bold"))
        self.txt.tag_configure("ok", foreground="#A5D6A7")
        self.txt.tag_configure("er", foreground="#EF9A9A")
        self._sablier(0.0)
        self._horloges(0.0, False)

    def _actions(self, boutons):
        for w in self.act.winfo_children():
            w.destroy()
        for txt_, col, cmd in boutons:
            self.bouton(self.act, txt_, col, cmd, 15, padx=18, pady=10).pack(side="left", padx=6)

    def _stop(self):
        self.stop.set()
        self.statut.config(text="■ " + L("J'arrête proprement…", "Stopping cleanly…"))

    def _horloges(self, f, actif):
        ec = time.time() - self.t0 if (actif or self.fin_t) and self.t0 else 0
        if self.fin_t:
            ec = self.fin_t - self.t0
        reste = None
        if actif and f > 0.03 and ec > 2:
            reste = ec * (1.0 - f) / f
        elif self.fin_t:
            reste = 0
        self.l_ec.config(text=t("⏱ ÉCOULÉ") + "  " + fmt_duree(ec if (actif or self.fin_t) else 0))
        self.l_re.config(text=t("⌛ RESTE") + "  " + (fmt_duree(reste) if (actif or self.fin_t) else "--:--"))
        self.l_pc.config(text="%d %%" % int(round(f * 100)))

    def _tic(self):
        if self.run:
            self._horloges(self.f_cur, True)
            self.after(500, self._tic)

    def _sablier(self, f):
        """Sablier 3D (mêmes formes que NETTOYAGE ANDROID PRO) : sable rouge → orange → jaune → vert foncé."""
        c = self.cv
        c.delete("all")
        k = self.k_sab

        def P(pts):
            out = []
            for x, y in pts:
                out += [x * k, y * k]
            return out

        def R(x0, y0, x1, y1, **kw):
            c.create_rectangle(x0 * k, y0 * k, x1 * k, y1 * k, **kw)

        f = max(0.0, min(1.0, f))
        col = couleur_sable(f)
        clair = mix(col, "#ffffff", 0.35)
        c.create_oval(14 * k, 205 * k, 136 * k, 219 * k, fill="#0b1014", outline="")
        R(16, 196, 134, 212, fill="#7b4a1d", outline="#4e2c0e")
        R(16, 196, 134, 200, fill="#a1672f", outline="")
        c.create_polygon(P(HG_CONTOUR_H), fill="#22313c", outline="")
        c.create_polygon(P(HG_CONTOUR_B), fill="#22313c", outline="")
        h = 82 * (1 - f)
        pas = 1.5
        y = max(28.0, 110 - h)
        while y < 110:
            xr = _interp(HG_HAUT_T, y)
            xl = 150 - xr
            R(xl, y, xr, y + pas, fill=col, outline=col)
            R(xl, y, xl + (xr - xl) * 0.28, y + pas, fill=clair, outline=clair)
            y += pas
        if f > 0.004:
            bord, apex = 192 - 58 * f, 192 - 70 * f - 6
            mont = []
            for i in range(31):
                u = i / 30.0
                mx = (1 - u) ** 2 * 75 + 2 * u * (1 - u) * 100 + u * u * 130
                my = (1 - u) ** 2 * apex + 2 * u * (1 - u) * bord + u * u * bord
                mont.append((mx - 75, my))
            tab_m = [(a, b) for a, b in mont]
            y = apex
            while y < 192:
                gl = _interp(HG_BAS_T, y) - 75
                if y >= bord:
                    hw = gl
                else:
                    hw = min(gl, _interp([(a, b) for a, b in tab_m], y))
                hw = max(hw, 0.0)
                R(75 - hw, y, 75 + hw, y + pas, fill=col, outline=col)
                R(75 - hw, y, 75 - hw + 2 * hw * 0.28, y + pas, fill=clair, outline=clair)
                y += pas
        if self.run and 0 < f < 1:
            c.create_line(75 * k, 108 * k, 75 * k, (192 - 70 * f - 6) * k, fill=col, width=2)
        c.create_polygon(P(HG_CONTOUR_H), fill="", outline="#8fb9cc", width=2)
        c.create_polygon(P(HG_CONTOUR_B), fill="", outline="#8fb9cc", width=2)
        c.create_line(P(_bez((40, 36), (42, 66), (60, 84), (66, 104), 12)), fill="#e8f4fa", width=3, smooth=True)
        c.create_line(P(_bez((40, 184), (42, 160), (52, 148), (58, 138), 12)), fill="#9fb9c8", width=2, smooth=True)
        R(18, 14, 132, 30, fill="#7b4a1d", outline="#4e2c0e")
        R(18, 14, 132, 18, fill="#a1672f", outline="")
        R(18, 27, 132, 30, fill="#4e2c0e", outline="")

    # ---- exemples en direct
    def _maj_ex(self):
        if "dossier" not in self.ex:
            return
        try:
            o = self.opts()
            e = ECH
            rel = dossier_relatif(e["dt"], e["lieu"], e["cam"], o)
            chemin = os.path.join(rel, e["nom"]) if rel else e["nom"]
            self.ex["dossier"].config(text=t("Exemple") + " :  " + chemin)
            nf = nom_fichier(e["nom"], e["dt"], e["lieu"], e["gps"], e["cam"], o, 1)
            self.ex["nom"].config(text=t("Exemple") + " :  " + e["nom"] + "  →  " + nf)
        except tk.TclError:
            pass

    # ---- lancement
    def _etat(self, actif):
        self.run = actif
        self.b_stop.config(state="normal" if actif else "disabled")
        try:
            self._barre()
        except tk.TclError:
            pass

    def _demarre(self, lancer):
        o = self.opts()
        if not o["src"] or not o["dst"] or not os.path.isdir(o["src"]):
            messagebox.showwarning(APP_NAME, t("Choisis d'abord le dossier des photos et le dossier d'arrivée."))
            return
        for k_, v_ in (("d_from", o["d_from"]), ("d_to", o["d_to"])):
            if o["usedate"] and v_.strip() and lire_date_option(v_) is None:
                messagebox.showwarning(APP_NAME, t("Date invalide (utilise AAAA-MM-JJ)."))
                return
        self.banniere.pack_forget()
        self.tree_f.pack_forget()
        self.txt_f.pack_forget()
        self.info.pack_forget()
        self._actions([])
        self.stop.clear()
        self.t0 = time.time()
        self.fin_t = 0
        self.f_cur = 0.0
        self.pb.config(style="Big.Horizontal.TProgressbar")
        self.pb["value"] = 0
        self.statut.config(text="⏳ " + L("Je prépare la liste des photos…", "Preparing the list of photos…"))
        self._montre(P_RUN)
        self._etat(True)
        self.after(500, self._tic)
        self._sablier(0.0)
        self._horloges(0.0, True)

        def tache():
            try:
                plan = construire_plan(o, lambda f, m: self.q.put(("prog", f * (0.3 if lancer else 1.0), m)), self.stop)
                self.q.put(("plan", plan, lancer, o))
            except Exception as e:
                self.q.put(("err", str(e)))
        threading.Thread(target=tache, daemon=True).start()

    def _plan_pret(self, plan, lancer, o):
        self.plan = plan
        if self.stop.is_set():
            self._etat(False)
            self.statut.config(text="■ " + t("ARRÊTÉ"))
            self._actions([("◀ " + L("Modifier les réglages", "Change settings"), "#455A64", lambda: self._aller(P_CHK))])
            return
        if not plan:
            self._etat(False)
            self.statut.config(text=t("Aucune photo trouvée."))
            messagebox.showinfo(APP_NAME, t("Aucune photo trouvée."))
            self._actions([("◀ " + L("Modifier les réglages", "Change settings"), "#455A64", lambda: self._aller(P_SRC))])
            return
        if not lancer:
            self.tree.delete(*self.tree.get_children())
            maxi = 500
            for it in plan[:maxi]:
                self.tree.insert("", "end", values=(it["src"], ("= " if it["dup"] else "") + it["dst"]))
            self.info.config(text="🔍 " + t("Aperçu : {0} fichiers (les {1} premiers sont affichés)",
                                          len(plan), min(maxi, len(plan))))
            self.info.pack(fill="x")
            self.tree_f.pack(fill="both", expand=True)
            self.statut.config(text="🔍 " + L("Voici l'aperçu : aucune photo n'a été touchée.",
                                              "Here is the preview: no photo has been touched."))
            self._etat(False)
            self.pb["value"] = 1000
            self.f_cur = 1.0
            self._sablier(1.0)
            self._horloges(1.0, False)
            self._actions([("▶ " + L("LANCER MAINTENANT", "START NOW"), VERT, lambda: self._demarre(True)),
                           ("◀ " + L("Modifier les réglages", "Change settings"), "#455A64", lambda: self._aller(P_CHK))])
            return
        if o["mode"] == "move":
            if not messagebox.askyesno(APP_NAME, t(
                    "Je vais DÉPLACER {0} fichiers. Chaque copie est vérifiée avant d'effacer l'original. Continuer ?",
                    sum(1 for x in plan if not x["dup"]))):
                self._etat(False)
                self.statut.config(text="■ " + t("ARRÊTÉ"))
                self._actions([("◀ " + L("Modifier les réglages", "Change settings"), "#455A64", lambda: self._aller(P_CHK))])
                return

        def exec_():
            try:
                res = executer(plan, o, lambda f, m: self.q.put(("prog", 0.3 + 0.7 * f, m)), self.stop)
                self.q.put(("done", res, o))
            except Exception as e:
                self.q.put(("err", str(e)))
        threading.Thread(target=exec_, daemon=True).start()

    def _set_prog(self, f, m):
        self.f_cur = max(0.0, min(1.0, f))
        self.pb["value"] = int(f * 1000)
        self.statut.config(text=m)
        self._sablier(max(0.0, min(1.0, f)))

    def _erreur(self, m):
        self._etat(False)
        self.statut.config(text="⚠ " + t("Erreur : {0}", m))
        self._actions([("◀ " + L("Modifier les réglages", "Change settings"), "#455A64", lambda: self._aller(P_CHK))])
        messagebox.showerror(APP_NAME, t("Erreur : {0}", m))

    # ---- résultat détaillé
    def _rapport(self, res, o, duree):
        """Retourne une liste de (texte, étiquette) décrivant en détail ce qui a été fait."""
        plan = [it for it in self.plan if not it["dup"]]
        cat = {"p": 0, "r": 0, "v": 0, "a": 0}
        taille = 0
        dossiers = {}
        dst = os.path.abspath(o["dst"])
        for it in plan:
            e = os.path.splitext(it["dst"])[1].lower()
            if e in EXT_SIDE:
                cat["a"] += 1
            elif e in EXT_RAW:
                cat["r"] += 1
            elif e in EXT_VIDEOS:
                cat["v"] += 1
            else:
                cat["p"] += 1
            taille += it.get("size", 0)
            rel = os.path.relpath(os.path.dirname(os.path.abspath(it["dst"])), dst)
            dossiers[rel if rel != "." else L("(à la racine)", "(at the root)")] = \
                dossiers.get(rel if rel != "." else L("(à la racine)", "(at the root)"), 0) + 1
        verbe = L("déplacés", "moved") if o["mode"] == "move" else L("copiés", "copied")
        out = []
        out.append(("✔ " if not res["arrete"] else "■ ", "t"))
        out[-1] = ((t("ARRÊTÉ") if res["arrete"] else t("TERMINÉ")) + "\n", "t")
        out.append((L("D'où : ", "From: ") + o["src"] + "\n", ""))
        out.append((L("Vers : ", "To:   ") + o["dst"] + "\n\n", ""))
        out.append((L("RÉSULTAT", "RESULT") + "\n", "t"))
        out.append(("  %d %s %s %s\n" % (res["ok"], L("fichiers", "files"), verbe, L("avec succès", "successfully")), "ok"))
        out.append(("  = %d %s · %d RAW · %d %s · %d %s\n" % (
            cat["p"], L("photos", "photos"), cat["r"], cat["v"], L("vidéos", "videos"), cat["a"],
            L("fichiers associés", "associated files")), ""))
        out.append(("  %d %s\n" % (res["dup"], L("doublons ignorés (déjà présents à l'arrivée)", "duplicates skipped (already at destination)")), ""))
        out.append(("  %d %s\n" % (res["err"], L("erreurs", "errors")), "er" if res["err"] else ""))
        if res.get("vides"):
            out.append(("  %d %s\n" % (res["vides"], L("dossiers vides supprimés à l'origine", "empty folders removed at the origin")), ""))
        out.append(("  %s %.1f %s\n" % (L("Volume traité :", "Volume handled:"), taille / 1048576.0, L("Mo", "MB")), ""))
        out.append((L("  Durée : ", "  Time: ") + duree + "\n\n", ""))
        if dossiers:
            out.append((L("DOSSIERS D'ARRIVÉE (selon le plan)", "DESTINATION FOLDERS (as planned)") + "\n", "t"))
            for nom, n in sorted(dossiers.items(), key=lambda x: -x[1])[:14]:
                out.append(("  %5d  %s\n" % (n, nom), ""))
            if len(dossiers) > 14:
                out.append(("  … +%d %s\n" % (len(dossiers) - 14, L("autres dossiers", "other folders")), ""))
            out.append(("\n", ""))
        if res["journal"]:
            out.append((L("Journal : ", "Journal: ") + res["journal"] + "\n", ""))
        if o["mode"] == "move" and not res["arrete"]:
            out.append((L("Tu peux annuler ce déplacement avec le bouton « Annuler le dernier rangement ».\n",
                          "You can undo this move with the “Undo the last sorting” button.\n"), ""))
        if res["erreurs"]:
            out.append(("\n" + L("ERREURS", "ERRORS") + "\n", "t"))
            for e in res["erreurs"][:40]:
                out.append(("  " + e + "\n", "er"))
        return out

    def _fini(self, res, o):
        self._etat(False)
        self.pb["value"] = 1000
        self.pb.config(style="Fin.Horizontal.TProgressbar")
        self.f_cur = 1.0
        self.fin_t = time.time()
        self._sablier(1.0)
        self._horloges(1.0, False)
        if res.get("journal") and o["mode"] == "move":
            self.cfg["dernier_journal"] = res["journal"]
            sauver_cfg(self.cfg)
        elif o["mode"] != "move":
            self.cfg["dernier_journal"] = ""
        duree = time.strftime("%H:%M:%S", time.gmtime(time.time() - self.t0))
        titre = t("ARRÊTÉ") if res["arrete"] else t("TERMINÉ")
        txt = ("■ " if res["arrete"] else "✔ ") + titre
        self.banniere.config(text=txt, bg=ROUGE if res["arrete"] else VERT)
        self.banniere.pack(fill="x", side="top", before=self.run_h)
        resume = t("{0} rangés · {1} doublons ignorés · {2} erreurs", res["ok"], res["dup"], res["err"])
        self.statut.config(text=resume + "   " + t("Durée : {0}", duree))
        rap = self._rapport(res, o, duree)
        self.txt.config(state="normal")
        self.txt.delete("1.0", "end")
        for s_, tag in rap:
            self.txt.insert("end", s_, tag)
        self.txt.config(state="disabled")
        self.tree_f.pack_forget()
        self.info.pack_forget()
        self.txt_f.pack(fill="both", expand=True)
        bts = [("📂 " + t("Ouvrir le dossier d'arrivée"), "#1565c0", lambda: self._ouvre(o["dst"])),
               ("🔁 " + L("Ranger d'autres photos", "Sort other photos"), COUL_P[5], self._recommencer),
               ("✖ " + L("Quitter", "Quit"), "#455A64", self._quitter)]
        if o["mode"] == "move" and not res["arrete"] and res.get("journal"):
            bts.insert(1, ("↩ " + t("Annuler le dernier rangement"), "#6d4c41", self._annuler_fin))
        self._actions(bts)
        threading.Thread(target=self._son, daemon=True).start()
        self.attributes("-topmost", True)
        self.lift()
        self.after(600, lambda: self.attributes("-topmost", False))
        self._resume(res, o, txt, resume, duree, rap)
        if o.get("openend") and not res["arrete"]:
            self._ouvre(o["dst"])

    def _annuler_fin(self):
        self._annuler()
        self._actions([("🔁 " + L("Ranger d'autres photos", "Sort other photos"), COUL_P[5], self._recommencer),
                       ("✖ " + L("Quitter", "Quit"), "#455A64", self._quitter)])

    def _recommencer(self):
        if self.run:
            return
        self.banniere.pack_forget()
        self.fin_t = 0
        self.vu = {P_ACC}
        self.v["src"].set("")
        self.ex["compte"].config(text="")
        self._montre(P_SRC)

    def _son(self):
        if winsound:
            try:
                for f_, d_ in ((880, 200), (1175, 200), (1568, 400)):
                    winsound.Beep(f_, d_)
            except Exception:
                pass

    def _resume(self, res, o, txt, resume, duree, rap):
        w = tk.Toplevel(self)
        w.title(APP_NAME)
        w.configure(bg=DARK)
        w.geometry("700x560")
        tk.Label(w, text=txt, bg=ROUGE if res["arrete"] else VERT, fg="white",
                 font=("Segoe UI", F(34), "bold"), pady=12).pack(fill="x")
        tk.Label(w, text=resume, bg=DARK, fg=FG, font=("Segoe UI", F(14), "bold"), wraplength=660, pady=8).pack()
        zt = tk.Text(w, height=12, bg="#1f262b", fg="#ECEFF1", font=("Consolas", F(11)), wrap="word", relief="flat",
                     padx=10, pady=6)
        zt.tag_configure("t", foreground="#80DEEA", font=("Consolas", F(11), "bold"))
        zt.tag_configure("ok", foreground="#A5D6A7")
        zt.tag_configure("er", foreground="#EF9A9A")
        for s_, tag in rap[1:]:
            zt.insert("end", s_, tag)
        zt.config(state="disabled")
        zt.pack(fill="both", expand=True, padx=14, pady=6)
        r = tk.Frame(w, bg=DARK)
        r.pack(pady=10)
        self.bouton(r, "📂 " + t("Ouvrir le dossier d'arrivée"), "#1565c0", lambda: self._ouvre(o["dst"]), 13,
                    padx=14, pady=8).pack(side="left", padx=6)
        self.bouton(r, t("Fermer"), "#455A64", w.destroy, 13, padx=14, pady=8).pack(side="left", padx=6)
        w.attributes("-topmost", True)
        w.after(600, lambda: w.attributes("-topmost", False))

    def _ouvre(self, d):
        try:
            if sys.platform == "win32":
                os.startfile(d)
            else:
                subprocess.Popen(["xdg-open", d])
        except Exception:
            pass

    # ---- aide intégrée + mode d'emploi PDF
    def _aide(self):
        i = self.page
        titre_fr, titre_en, txt_fr, txt_en = AIDE[i]
        w = tk.Toplevel(self)
        w.title(APP_NAME + " — " + L("Aide", "Help"))
        w.configure(bg=DARK)
        w.geometry("780x640")
        tk.Label(w, text="❓ " + L(titre_fr, titre_en), bg="#F9A825", fg="black",
                 font=("Segoe UI", F(18), "bold"), pady=8, anchor="w", padx=14).pack(fill="x")
        zt = tk.Text(w, bg="#1f262b", fg="#ECEFF1", font=("Segoe UI", F(13)), wrap="word", relief="flat", padx=14, pady=10)
        zt.tag_configure("g", foreground="#80DEEA", font=("Segoe UI", F(13), "bold"))
        zt.insert("end", L(txt_fr, txt_en) + "\n\n")
        zt.insert("end", "📚 " + L("Petit lexique", "Mini glossary") + "\n", "g")
        for nf, ne, df, de in GLOSS:
            zt.insert("end", "• " + L(nf, ne) + " : ", "g")
            zt.insert("end", L(df, de) + "\n")
        zt.config(state="disabled")
        zt.pack(fill="both", expand=True, padx=10, pady=8)
        r = tk.Frame(w, bg=DARK)
        r.pack(pady=8)
        self.bouton(r, "📖 " + L("Ouvrir le mode d'emploi (PDF)", "Open the user guide (PDF)"), "#5D4037", self._pdf, 13,
                    padx=14, pady=8).pack(side="left", padx=6)
        self.bouton(r, L("Fermer", "Close"), "#455A64", w.destroy, 13, padx=14, pady=8).pack(side="left", padx=6)

    def _pdf(self):
        nom = PDF_FR if _LANG[0] == "fr" else PDF_EN
        bases = []
        try:
            bases.append(os.path.dirname(os.path.abspath(__file__)))
        except NameError:
            pass
        bases += [os.path.dirname(os.path.abspath(sys.argv[0])), getattr(sys, "_MEIPASS", ""), os.getcwd(),
                  os.path.join(os.path.expanduser("~"), "Desktop"), os.path.join(os.path.expanduser("~"), "Documents")]
        for b in bases:
            if b and os.path.isfile(os.path.join(b, nom)):
                self._ouvre(os.path.join(b, nom))
                return
        messagebox.showinfo(APP_NAME, L(
            "Le fichier « {0} » n'est pas à côté du logiciel. Mets-le dans le même dossier que PHOTO MOVE PRO, puis clique de nouveau.",
            "The file “{0}” is not next to the software. Put it in the same folder as PHOTO MOVE PRO, then click again.", nom))

    def _pompe(self):
        try:
            while True:
                m = self.q.get_nowait()
                if m[0] == "prog":
                    self._set_prog(m[1], m[2])
                elif m[0] == "plan":
                    self._plan_pret(m[1], m[2], m[3])
                elif m[0] == "done":
                    self._fini(m[1], m[2])
                elif m[0] == "err":
                    self._erreur(m[1])
                elif m[0] == "compte":
                    if m[1] == self.v["src"].get() and "compte" in self.ex:
                        n = m[2]
                        self.compte["n"] = n
                        tot = n["p"] + n["r"] + n["v"]
                        if tot:
                            self.ex["compte"].config(
                                text="✔ %d %s · %d RAW · %d %s" % (n["p"], L("photos", "photos"), n["r"], n["v"],
                                                                  L("vidéos", "videos")), fg="#A5D6A7")
                        else:
                            self.ex["compte"].config(
                                text="⚠ " + L("Aucune photo trouvée ici. Vérifie le dossier (ou coche « sous-dossiers »).",
                                              "No photo found here. Check the folder (or tick “sub-folders”)."), fg="#FFAB91")
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self.after(80, self._pompe)

    def _quitter(self):
        self.stop.set()
        self.cfg["v"] = self.opts()
        self.cfg["lang"] = _LANG[0]
        sauver_cfg(self.cfg)
        self.destroy()


def main():
    if tk is None:
        print("tkinter est nécessaire.")
        return
    App().mainloop()


if __name__ == "__main__":
    main()
