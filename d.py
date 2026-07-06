import sys,time
import cv2
import numpy as np
from PIL import Image
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QPushButton, 
                             QVBoxLayout, QHBoxLayout, QMessageBox, QFileDialog,
                             QGraphicsScene, QGraphicsView, QGraphicsPixmapItem, QGraphicsEllipseItem, QLabel)
from PyQt5.QtGui import QImage, QPixmap, QPen, QColor, QPainter, QMovie
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QObject, QSize

class CornerHandle(QGraphicsEllipseItem):
    """Interactive handle representing one corner of the crop polygon."""
    def __init__(self, x, y, radius=12, parent_scene=None):
        super().__init__(-radius, -radius, radius * 2, radius * 2)
        self.setPos(x, y)
        self.setBrush(QColor(46, 204, 113)) # Emerald Green
        self.setPen(QPen(QColor(255, 255, 255), 2))
        self.setFlags(QGraphicsEllipseItem.ItemIsMovable | QGraphicsEllipseItem.ItemSendsGeometryChanges)
        self.parent_scene = parent_scene

    def itemChange(self, change, value):
        if change == QGraphicsEllipseItem.ItemPositionChange and self.parent_scene:
            self.parent_scene.update_lines()
        return super().itemChange(change, value)


class ScanScene(QGraphicsScene):
    """Canvas managing the document image and interactive crop overlay."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.pixmap_item = None
        self.handles = []
        self.lines = []

    def set_image(self, cv_img):
        self.clear()
        self.handles = []
        self.lines = []
        
        h, w, ch = cv_img.shape
        bytes_per_line = ch * w
        q_img = QImage(cv_img.data, w, h, bytes_per_line, QImage.Format_RGB888).rgbSwapped()
        pixmap = QPixmap.fromImage(q_img)
        self.pixmap_item = QGraphicsPixmapItem(pixmap)
        self.addItem(self.pixmap_item)
        self.setSceneRect(0, 0, w, h)

    def update_lines(self):
        for line in self.lines:
            self.removeItem(line)
        self.lines.clear()
        if len(self.handles) < 4:
            return
        pen = QPen(QColor(46, 204, 113), 3, Qt.DashLine)
        for i in range(4):
            pt1 = self.handles[i].pos()
            pt2 = self.handles[(i + 1) % 4].pos()
            line = self.addLine(pt1.x(), pt1.y(), pt2.x(), pt2.y(), pen)
            self.lines.append(line)

    def get_selected_points(self):
        return np.array([[h.pos().x(), h.pos().y()] for h in self.handles], dtype="float32")


class ZoomableGraphicsView(QGraphicsView):
    """Custom view component handling mouse wheel scroll inputs for scaling canvas windows."""
    def __init__(self, scene, parent=None):
        super().__init__(scene, parent)
        self.setRenderHint(QPainter.Antialiasing)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.ScrollHandDrag)

    def wheelEvent(self, event):
        zoom_in_factor = 1.15
        zoom_out_factor = 0.85
        factor = zoom_in_factor if event.angleDelta().y() > 0 else zoom_out_factor
        self.scale(factor, factor)


class ScanWorker(QThread):
    """Runs image processing in a background thread."""
    auto_detect_done = pyqtSignal(object)
    warp_done = pyqtSignal(object)
    elapsed_time = pyqtSignal(float)   # Emits processing time in seconds

    def __init__(self):
        super().__init__()

        self.task_mode = ""
        self.cv_image = None
        self.rect_points = None
        
        # Minimum loading time (seconds)
        self.render_delay = 2.0

    def run(self):
        start = time.perf_counter()

        if self.cv_image is None:
            return

        # ------------------------
        # Detect document
        # ------------------------
        if self.task_mode == "detect":

            gray = cv2.cvtColor(self.cv_image, cv2.COLOR_BGR2GRAY)
            blurred = cv2.GaussianBlur(gray, (5, 5), 0)
            edged = cv2.Canny(blurred, 75, 200)

            contours, _ = cv2.findContours(
                edged,
                cv2.RETR_LIST,
                cv2.CHAIN_APPROX_SIMPLE,
            )

            contours = sorted(
                contours,
                key=cv2.contourArea,
                reverse=True
            )[:5]

            screen_cnt = None

            for contour in contours:

                peri = cv2.arcLength(contour, True)

                approx = cv2.approxPolyDP(
                    contour,
                    0.02 * peri,
                    True,
                )

                if len(approx) == 4:
                    screen_cnt = approx
                    break

                elapsed = time.perf_counter() - start

                # Keep loader visible for at least render_delay seconds
                if elapsed < self.render_delay:
                    time.sleep(self.render_delay - elapsed)

                self.elapsed_time.emit(time.perf_counter() - start)
                self.auto_detect_done.emit(screen_cnt)

                
           

        # ------------------------
        # Perspective transform
        # ------------------------
        elif self.task_mode == "warp":

            if self.rect_points is None:
                return

            (tl, tr, br, bl) = self.rect_points

            widthA = np.linalg.norm(br - bl)
            widthB = np.linalg.norm(tr - tl)
            maxWidth = int(max(widthA, widthB))

            heightA = np.linalg.norm(tr - br)
            heightB = np.linalg.norm(tl - bl)
            maxHeight = int(max(heightA, heightB))

            if maxWidth <= 0 or maxHeight <= 0:
                return

            dst = np.array(
                [
                    [0, 0],
                    [maxWidth - 1, 0],
                    [maxWidth - 1, maxHeight - 1],
                    [0, maxHeight - 1],
                ],
                dtype="float32",
            )

            matrix = cv2.getPerspectiveTransform(
                self.rect_points,
                dst,
            )

            warped = cv2.warpPerspective(
                self.cv_image,
                matrix,
                (maxWidth, maxHeight),
            )

            gray = cv2.cvtColor(
                warped,
                cv2.COLOR_BGR2GRAY,
            )

            scanned = cv2.adaptiveThreshold(
                gray,
                255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY,
                11,
                2,
            )

            elapsed = time.perf_counter() - start

            # Keep loader visible for at least render_delay seconds
            if elapsed < self.render_delay:
                time.sleep(self.render_delay - elapsed)

            self.elapsed_time.emit(time.perf_counter() - start)
            self.warp_done.emit(scanned)


class AdvancedDocScannerApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cv_image = None
        self.scanned_image = None
        
        # Configure worker thread
        self.worker = ScanWorker()
        self.worker.auto_detect_done.connect(self.on_detect_finished)
        self.worker.warp_done.connect(self.on_warp_finished) # FIX: Removed double .worker
        self.worker.elapsed_time.connect(self.show_processing_time)
        
        self.initUI()

    def initUI(self):
        self.setWindowTitle("Asynchronous AI Document Scanner with Overlay Loader")
        self.setGeometry(100, 100, 800, 650)

        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        main_layout = QVBoxLayout(main_widget)
        view_layout = QHBoxLayout()

        # Left interactive panel layout
        self.scene_left = ScanScene()
        self.view_left = ZoomableGraphicsView(self.scene_left, self)
        self.view_left.setStyleSheet("border: 2px solid #bdc3c7; background-color: #2c3e50;")
        
        # Right interactive panel layout
        self.scene_right = QGraphicsScene()
        self.view_right = ZoomableGraphicsView(self.scene_right, self)
        self.view_right.setStyleSheet("border: 2px solid #2ecc71; background-color: #2c3e50;")

        # Container widgets to handle overlay layouts safely
        left_container = QWidget()
        left_box = QVBoxLayout(left_container)
        left_box.setContentsMargins(0, 0, 0, 0)
        left_box.addWidget(self.view_left)

        right_container = QWidget()
        right_box = QVBoxLayout(right_container)
        right_box.setContentsMargins(0, 0, 0, 0)
        right_box.addWidget(self.view_right)

        view_layout.addWidget(left_container, 1)
        view_layout.addWidget(right_container, 1)

        # Loader components
        # self.loader_label = QLabel(self)
        # self.loader_label.setAlignment(Qt.AlignCenter)
        # self.loader_label.setText("⚙️ Processing Document Pipeline... Please Wait...")
        # self.loader_label.setStyleSheet("color: #ffffff; font-size: 16px; font-weight: bold; background-color: rgba(0, 0, 0, 180); border-radius: 8px;")
        # self.loader_label.hide()

        # Loader
        self.loader_label = QLabel(self)
        self.loader_label.setAlignment(Qt.AlignCenter)
        # self.loader_label.setStyleSheet("""
        #     background: rgba(0, 0, 0, 180);
        #     border-radius:60px;
        # """)

        self.loader_movie = QMovie("Loader.gif")   # Path to your GIF
        self.loader_movie.setScaledSize(QSize(100, 100))
        self.loader_label.setMovie(self.loader_movie)

        self.loader_label.hide()

        # Bottom controls layout
        control_layout = QHBoxLayout()
        self.btn_open = QPushButton("📂 Open Photo")
        self.btn_open.setFixedHeight(40)
        self.btn_open.clicked.connect(self.open_image)

        self.btn_full = QPushButton("📸 Capture Entire Canvas")
        self.btn_full.setFixedHeight(40)
        self.btn_full.setEnabled(False)
        self.btn_full.clicked.connect(self.capture_full_image)

        self.btn_warp = QPushButton("⚙️ Recrop Document")
        self.btn_warp.setFixedHeight(40)
        self.btn_warp.setEnabled(False)
        self.btn_warp.clicked.connect(self.start_warp_processing)

        self.btn_save = QPushButton("💾 Save Scan")
        self.btn_save.setFixedHeight(40)
        self.btn_save.setEnabled(False)
        self.btn_save.clicked.connect(self.save_image)

        control_layout.addWidget(self.btn_open)
        control_layout.addWidget(self.btn_full)
        control_layout.addWidget(self.btn_warp)
        control_layout.addWidget(self.btn_save)

        main_layout.addLayout(view_layout, 1)
        main_layout.addLayout(control_layout)

    def show_loader(self):

        self.center_loader()
        self.loader_movie.start()
        self.loader_label.show()
        self.setEnabled_buttons(False)

    def hide_loader(self):
        self.loader_movie.stop()
        self.loader_label.hide()
        self.setEnabled_buttons(True)

    def setEnabled_buttons(self, status):
        self.btn_open.setEnabled(status)
        self.btn_full.setEnabled(status if self.cv_image is not None else False)
        self.btn_warp.setEnabled(status if self.cv_image is not None else False)
        self.btn_save.setEnabled(status if self.scanned_image is not None else False)


    def center_loader(self):
        width = 400
        height = 80

        x = int((self.width() - width) / 2)
        y = int((self.height() - height) / 2)

        self.loader_label.setGeometry(x, y, width, height)

    def open_image(self):
        file_name, _ = QFileDialog.getOpenFileName(
            self,
            "Open Document Image",
            "",
            "Images (*.png *.jpg *.jpeg)"
        )

        if file_name:
            self.cv_image = cv2.imread(file_name)

            if self.cv_image is None:
                QMessageBox.warning(self, "Error", "Unable to open image.")
                return

            self.scene_left.set_image(self.cv_image)
            self.view_left.fitInView(
                self.scene_left.itemsBoundingRect(),
                Qt.KeepAspectRatio
            )

            self.show_loader()

            self.worker.task_mode = "detect"
            self.worker.cv_image = self.cv_image
            self.worker.start()

    def on_detect_finished(self, screen_cnt):
        self.hide_loader()

        if screen_cnt is not None:
            pts = screen_cnt.reshape(4, 2)
            pts = self.order_points(pts)

            self.scene_left.handles.clear()

            for pt in pts:
                handle = CornerHandle(
                    float(pt[0]),
                    float(pt[1]),
                    radius=12,
                    parent_scene=self.scene_left
                )
                self.scene_left.addItem(handle)
                self.scene_left.handles.append(handle)

            self.scene_left.update_lines()
            self.start_warp_processing()

        else:
            self.capture_full_image()

    def start_warp_processing(self):
        if self.cv_image is None:
            return

        if len(self.scene_left.handles) != 4:
            return

        self.show_loader()

        pts = self.scene_left.get_selected_points()
        rect = self.order_points(pts)

        self.worker.task_mode = "warp"
        self.worker.cv_image = self.cv_image
        self.worker.rect_points = rect
        self.worker.start()

    def on_warp_finished(self, scanned_image):
        self.scanned_image = scanned_image

        self.scene_right.clear()

        h, w = self.scanned_image.shape

        q_img = QImage(
            self.scanned_image.data,
            w,
            h,
            w,
            QImage.Format_Grayscale8
        )

        pixmap = QPixmap.fromImage(q_img)
        pixmap_item = QGraphicsPixmapItem(pixmap)

        self.scene_right.addItem(pixmap_item)
        self.scene_right.setSceneRect(0, 0, w, h)

        self.view_right.resetTransform()
        self.view_right.fitInView(
            self.scene_right.itemsBoundingRect(),
            Qt.KeepAspectRatio
        )

        self.hide_loader()

    def order_points(self, pts):
        rect = np.zeros((4, 2), dtype="float32")

        s = pts.sum(axis=1)
        rect[0] = pts[np.argmin(s)]   # Top-left
        rect[2] = pts[np.argmax(s)]   # Bottom-right

        diff = np.diff(pts, axis=1)
        rect[1] = pts[np.argmin(diff)]   # Top-right
        rect[3] = pts[np.argmax(diff)]   # Bottom-left

        return rect

    def capture_full_image(self):
        if self.cv_image is None:
            return

        h, w, _ = self.cv_image.shape

        full_canvas_pts = np.array(
            [
                [0, 0],
                [w - 1, 0],
                [w - 1, h - 1],
                [0, h - 1]
            ],
            dtype="float32"
        )

        for handle in self.scene_left.handles:
            self.scene_left.removeItem(handle)

        self.scene_left.handles.clear()

        for pt in full_canvas_pts:
            handle = CornerHandle(
                float(pt[0]),
                float(pt[1]),
                radius=12,
                parent_scene=self.scene_left
            )
            self.scene_left.addItem(handle)
            self.scene_left.handles.append(handle)

        self.scene_left.update_lines()
        self.start_warp_processing()

    def save_image(self):
        if self.scanned_image is None:
            return

        file_name, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Save Scanned Image",
            "",
            "PDF Document (*.pdf);;PNG Image (*.png);;JPEG Image (*.jpg)"
        )

        if file_name:
            # 1. Force the correct extension if the user forgot to type it
            ext = selected_filter.split("(*")[-1].split(")")[0]  # Extracts '.png', '.jpg', or '.pdf'
            if not file_name.lower().endswith(ext):
                file_name += ext

            try:
                # 2. Handle PDF creation separately using Pillow
                if file_name.lower().endswith('.pdf'):
                    # Convert OpenCV BGR to PIL RGB format
                    rgb_image = cv2.cvtColor(self.scanned_image, cv2.COLOR_BGR2RGB)
                    pil_img = Image.fromarray(rgb_image)
                    
                    # Save as PDF
                    pil_img.save(file_name, "PDF", resolution=100.0)
                
                # 3. Handle standard image formats using OpenCV
                else:
                    cv2.imwrite(file_name, self.scanned_image)

                QMessageBox.information(
                    self,
                    "Saved",
                    "Document successfully saved!"
                )
                
            except Exception as e:
                QMessageBox.critical(
                    self,
                    "Error",
                    f"Failed to save file: {str(e)}"
                )

    def resizeEvent(self, event):
        self.center_loader()

        if self.cv_image is not None:
            self.view_left.fitInView(
                self.scene_left.itemsBoundingRect(),
                Qt.KeepAspectRatio
            )

        if self.scanned_image is not None:
            self.view_right.fitInView(
                self.scene_right.itemsBoundingRect(),
                Qt.KeepAspectRatio
            )

        super().resizeEvent(event)

    def show_processing_time(self, seconds):
        # print(f"Processing Time: {seconds:.3f} seconds")
        self.statusBar().showMessage(
            f"Processing completed in {seconds:.3f} seconds",
            5000
        )

if __name__ == '__main__':
    app = QApplication(sys.argv)
    ex = AdvancedDocScannerApp()
    ex.show()
    sys.exit(app.exec_())