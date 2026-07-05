import sys
import cv2
import numpy as np
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QPushButton, 
                             QVBoxLayout, QHBoxLayout, QLabel, QFileDialog, QMessageBox,
                             QGraphicsScene, QGraphicsView, QGraphicsPixmapItem, QGraphicsEllipseItem)
from PyQt5.QtGui import QImage, QPixmap, QPen, QColor, QPainter
from PyQt5.QtCore import Qt

class CornerHandle(QGraphicsEllipseItem):
    def __init__(self, x, y, radius=12, parent_scene=None):
        super().__init__(-radius, -radius, radius * 2, radius * 2)
        self.setPos(x, y)
        self.setBrush(QColor(46, 204, 113)) 
        self.setPen(QPen(QColor(255, 255, 255), 2))
        self.setFlags(QGraphicsEllipseItem.ItemIsMovable | QGraphicsEllipseItem.ItemSendsGeometryChanges)
        self.parent_scene = parent_scene

    def itemChange(self, change, value):
        if change == QGraphicsEllipseItem.ItemPositionChange and self.parent_scene:
            self.parent_scene.update_lines()
        return super().itemChange(change, value)

class ScanScene(QGraphicsScene):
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


class AdvancedDocScannerApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cv_image = None
        self.scanned_image = None
        self.initUI()

    def initUI(self):
        self.setWindowTitle("AI Document Scanner")
        self.setGeometry(100, 100, 900, 750)

        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        main_layout = QVBoxLayout(main_widget)
        view_layout = QHBoxLayout()

        self.scene = ScanScene()
        self.view = ZoomableGraphicsView(self.scene)
        self.view.setStyleSheet("border: 2px solid #bdc3c7; background-color: #2c3e50;")
        # /////////////
        self.scene2 = ScanScene()
        self.view2 = ZoomableGraphicsView(self.scene)
        self.view2.setStyleSheet("border: 2px solid #bdc3c7; background-color: #2c3e50;")
        
        self.lbl_scan = QLabel("Scanned Output Display")
        self.lbl_scan.setAlignment(Qt.AlignCenter)
        self.lbl_scan.setStyleSheet("border: 2px solid #2ecc71; background-color: #f8f9fa;")

        view_layout.addWidget(self.view, 1)
        view_layout.addWidget(self.lbl_scan, 1)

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
        self.btn_warp.clicked.connect(self.warp_selected_roi)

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

    def open_image(self):
        file_name, _ = QFileDialog.getOpenFileName(self, "Open Document Image", "", "Images (*.png *.jpg *.jpeg)")
        if file_name:
            self.cv_image = cv2.imread(file_name)
            self.scene.set_image(self.cv_image)
            self.view.fitInView(self.scene.itemsBoundingRect(), Qt.KeepAspectRatio)
            self.btn_full.setEnabled(True)
            self.btn_warp.setEnabled(True)
            self.detect_or_fallback()

    def detect_or_fallback(self):
        gray = cv2.cvtColor(self.cv_image, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edged = cv2.Canny(blurred, 75, 200)

        cnts, _ = cv2.findContours(edged.copy(), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        cnts = sorted(cnts, key=cv2.contourArea, reverse=True)[:3]
        screen_cnt = None

        for c in cnts:
            peri = cv2.arcLength(c, True)
            approx = cv2.approxPolyDP(c, 0.02 * peri, True)
            if len(approx) == 4:
                screen_cnt = approx
                break

        if screen_cnt is not None:
            pts = screen_cnt.reshape(4, 2)
            pts = self.order_points(pts)
            # FIX: Extract individual scalar indexes explicitly
            for pt in pts:
                handle = CornerHandle(float(pt[0]), float(pt[1]), radius=12, parent_scene=self.scene)
                self.scene.addItem(handle)
                self.scene.handles.append(handle)
            self.scene.update_lines()
            self.warp_selected_roi()
        else:
            self.capture_full_image()

    def order_points(self, pts):
        rect = np.zeros((4, 2), dtype="float32")
        s = pts.sum(axis=1)
        rect[0] = pts[np.argmin(s)] 
        rect[2] = pts[np.argmax(s)] 
        
        diff = np.diff(pts, axis=1)
        rect[1] = pts[np.argmin(diff)] 
        rect[3] = pts[np.argmax(diff)] 
        return rect

    def capture_full_image(self):
        if self.cv_image is None:
            return
        h, w, _ = self.cv_image.shape
        full_canvas_pts = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype="float32")
        
        for handle in self.scene.handles:
            self.scene.removeItem(handle)
        self.scene.handles.clear()
        
        # FIX: Extract individual scalar indexes explicitly
        for pt in full_canvas_pts:
            handle = CornerHandle(float(pt[0]), float(pt[1]), radius=12, parent_scene=self.scene)
            self.scene.addItem(handle)
            self.scene.handles.append(handle)
            
        self.scene.update_lines()
        self.warp_selected_roi()

    def warp_selected_roi(self):
        if self.cv_image is None or len(self.scene.handles) != 4:
            return

        pts = self.scene.get_selected_points()
        rect = self.order_points(pts)
        (tl, tr, br, bl) = rect

        widthA = np.sqrt(((br[0] - bl[0]) ** 2) + ((br[1] - bl[1]) ** 2))
        widthB = np.sqrt(((tr[0] - tl[0]) ** 2) + ((tr[1] - tl[1]) ** 2))
        max_width = max(int(widthA), int(widthB))

        heightA = np.sqrt(((tr[0] - br[0]) ** 2) + ((tr[1] - br[1]) ** 2))
        heightB = np.sqrt(((tl[0] - bl[0]) ** 2) + ((tl[1] - bl[1]) ** 2))
        max_height = max(int(heightA), int(heightB))

        dst = np.array([[0,0],
            [max_width - 1, 0],
            [max_width - 1, max_height - 1],
            [0, max_height - 1]
        ], dtype="float32")

        M = cv2.getPerspectiveTransform(rect, dst)
        warped = cv2.warpPerspective(self.cv_image, M, (max_width, max_height))
        
        warped_gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
        self.scanned_image = cv2.adaptiveThreshold(
            warped_gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2
        )

        h, w = self.scanned_image.shape
        q_img = QImage(self.scanned_image.data, w, h, w, QImage.Format_Grayscale8)
        pixmap = QPixmap.fromImage(q_img)
        scaled_pixmap = pixmap.scaled(self.lbl_scan.width(), self.lbl_scan.height(), 
                                      Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.lbl_scan.setPixmap(scaled_pixmap)
        cv2.imwrite("scans/AG_VISION/scan_image.jpg", self.scanned_image)
        self.btn_save.setEnabled(True)

    def save_image(self):
        if self.scanned_image is not None:
            file_name, _ = QFileDialog.getSaveFileName(self, "Save Scanned Image", "", "PNG Image (*.png);;JPEG Image (*.jpg)")
            if file_name:
                cv2.imwrite(file_name, self.scanned_image)
                QMessageBox.information(self, "Saved", "Document successfully saved!")

    def resizeEvent(self, event):
        if self.cv_image is not None:
            self.view.fitInView(self.scene.itemsBoundingRect(), Qt.KeepAspectRatio)
        super().resizeEvent(event)

if __name__ == '__main__':
    app = QApplication(sys.argv)
    ex = AdvancedDocScannerApp()
    ex.show()
    sys.exit(app.exec_())
