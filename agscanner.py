import sys
import os
from pathlib import Path
from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QComboBox, QSlider, QSpinBox, QFrame, QListWidget,
    QTabWidget, QLineEdit,QFileDialog, QComboBox, QMessageBox,QListWidget, QListWidgetItem,QFormLayout,
    QCompleter,QGraphicsView, QGraphicsScene
)

from PyQt5.QtGui import QIcon
from PyQt5.QtCore import QSize,Qt,QStringListModel,QSortFilterProxyModel
from PyQt5.QtGui import QPixmap, QPainter
# from win32com.client import Dispatch
from PIL import Image
import pandas as pd

import cv2
import matplotlib.pyplot as plt
import numpy as np


class ImageViewer(QGraphicsView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.pixmap_item = None
        
        # Enable smooth image scaling
        self.setRenderHint(QPainter.Antialiasing)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        
        # Center the zoom transformation on the mouse cursor
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorUnderMouse)
        
        # Enable click-and-drag panning
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        
        # Hide scrollbars for a cleaner canvas look
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def set_image(self, file_path):
        """Loads and displays a new image."""
        pixmap = QPixmap(file_path)
        if pixmap.isNull():
            return
            
        self.scene.clear()
        self.pixmap_item = self.scene.addPixmap(pixmap)
        self.scene.setSceneRect(self.pixmap_item.boundingRect())
        
        # Fit the image to the screen on initial load
        self.fitInView(self.pixmap_item, Qt.KeepAspectRatio)

    def wheelEvent(self, event):
        """Intercepts system scroll wheel increments to scale canvas zoom levels."""
        zoom_in_factor = 1.15
        zoom_out_factor = 0.85

        # Calculate wheel rotation delta step vectors
        if event.angleDelta().y() > 0:
            factor = zoom_in_factor
        else:
            factor = zoom_out_factor

        self.scale(factor, factor)

class ScannerApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Scanner App (Canon WIA)")
        self.setGeometry(100, 100, 1000, 600)
        self.setStyleSheet("background-color: #333; color: #eee; font-size:15px; font-weight: 300")
        self.insideScans = "scans"
        self.path = Path(__file__).parent / self.insideScans
        self.init_ui()

    def init_ui(self):
        # ===== MAIN HORIZONTAL LAYOUT =====
        main_layout = QHBoxLayout()

        # ===== LEFT SIDE (CONTROLS) =====
        left_layout = QVBoxLayout()

        # left_layout.addWidget(QLabel("SITE:"))
         # Product dropdown with search

        self.site_combo = QComboBox()
        self.site_combo.setFixedHeight(35)
        self.site_combo.setFixedWidth(350)

        # Ensure folder exists
        self.path = Path.cwd() / "scans"
        self.path.mkdir(exist_ok=True)

        form_layout = QFormLayout()

        # self.supplier_input = QLineEdit()
        # self.supplier_input = QComboBox()
        # self.supplier_input.setFixedHeight(35)
        # self.supplier_input.setFixedWidth(350)
        self.image_path = QLineEdit()
        self.image_path.setFixedHeight(35)
        self.image_path.setFixedWidth(350)
        self.amount_input = QLineEdit()
        self.amount_input.setFixedHeight(35)
        self.amount_input.setFixedWidth(350)

        # suppliers = self.load_suppliers_from_excel("suppliers.xlsx")

        

        # self.supplier_input.setPlaceholderText("Enter supplier name")
        self.image_path.setPlaceholderText("image path")
        # self.amount_input.setPlaceholderText("Enter amount")

        form_layout.addRow("Image:", self.image_path)
        # form_layout.addRow("Amount:", self.amount_input)

        left_layout.addLayout(form_layout)


        # Buttons
        self.open_btn = QPushButton("Open")
        self.open_btn.clicked.connect(self.browse)
        # self.open_btn.clicked.connect(self.addFiles)
        self.save_btn = QPushButton("Save")
        self.save_btn.clicked.connect(self.save_file)

        self.bright_btn = QPushButton("Brightening")
        self.bright_btn.clicked.connect(self.brightening)

        self.shapen_btn = QPushButton("Shapen")
        self.shapen_btn.clicked.connect(self.shapen)

        left_layout.addWidget(self.open_btn)
        left_layout.addWidget(self.save_btn)
        left_layout.addWidget(self.bright_btn)
        left_layout.addWidget(self.shapen_btn)

        left_layout.addStretch()  # pushes everything up

        # ===== RIGHT SIDE (PREVIEW BIG AREA) =====
        right_layout = QVBoxLayout()

        self.viewer = ImageViewer()

        self.preview = QLabel("Preview will appear here")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet("""
            border: 2px solid gray;
            background-color: #eee;
        """)

        # Make preview expand fully
        self.preview.setMinimumSize(400, 600)

        right_layout.addWidget(self.viewer)

        # ===== ADD BOTH SIDES =====
        main_layout.addLayout(left_layout, 1)   # small width
        main_layout.addLayout(right_layout, 3)  # bigger width

        self.setLayout(main_layout)

    def browse(self):
        global file_path
        # Options for the file dialog
        options = QFileDialog.Options()
        
        # Open file explorer and filter specifically for standard image files
        file_path, _ = QFileDialog.getOpenFileName(
            self, 
            "Open Image File", 
            "", 
            "Image Files (*.png *.jpg *.jpeg *.bmp *.gif);;All Files (*)", 
            options=options
        )

        # self.image_path.setText(file_path)

        # If a file was selected, load and display it
        if file_path:
            self.viewer.set_image(file_path)
            # pixmap = QPixmap(file_path)
            
            # if not pixmap.isNull():
            #     self.preview.setPixmap(pixmap)
        else:
            self.viewer.setText("Failed to load a valid image file.")

    def brightening(self):
        global file_path
        image = cv2.imread(file_path)

        if image is None:
            print("Image not found")
            exit()

        image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

        plt.subplot(1, 2, 1)
        plt.title("Original")
        plt.imshow(image)
        plt.axis('off')

        brightness = 10
        contrast = 1.5

        image2 = cv2.addWeighted(
            image,
            contrast,
            np.zeros(image.shape, image.dtype),
            0,
            brightness
        )
        cv2.imwrite('sharpened_image.jpg', image)

        plt.subplot(1, 2, 2)
        plt.title("Brightness & Contrast")
        plt.imshow(image2)
        plt.axis('off')

        plt.show()
    
    def shapen(self):
        global file_path
        image = cv2.imread(file_path)

        plt.subplot(1, 2, 1)
        plt.title("Original")
        plt.imshow(image)

        kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]])

        sharpened_image = cv2.filter2D(image, -1, kernel)

        cv2.imwrite('sharpened_image.jpg', sharpened_image)

        plt.subplot(1, 2, 2)
        plt.title("Sharpening")
        plt.imshow(sharpened_image)
        plt.show()

    def save_file(self):
        print(self.path/self.site_combo.currentText())
        print(self.currentTabName)
        # if not self.image_path:
        #     QMessageBox.warning(self, "Warning", "No scanned image")
        #     return
        print(self.path/self.image_path)
        # # Define the file to be moved
        # source_file = Path(self.image_path)

        # # Define the location to put the file
        # destination = Path("data/new/location")

        # # Create the directories if they don't exist
        # destination.mkdir(parents=True)

        # # Move the file
        # source_file.replace(destination / source_file.name)

# /////////////////////////
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle('Fusion') 
    window = ScannerApp()
    window.show()
    sys.exit(app.exec_())