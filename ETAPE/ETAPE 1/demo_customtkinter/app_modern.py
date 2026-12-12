"""Nouvelle interface CustomTkinter pour Tricolor AI.

L'interface historique reste dans app.py. Cette fenêtre hérite de son moteur
d'inférence, du suivi, des alertes Telegram, des zones et des métriques.
"""

from __future__ import annotations

import os
import json
import hashlib
import math
import queue
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote
import customtkinter as ctk
import cv2
import numpy as np
from tkinter import Canvas
from PIL import Image, ImageTk
import supervision as sv

import app as backend
from app import Demo, DIRECTIONS, NO_ZONES, VIDEO_EXTENSIONS, discover_camera_sources
from app import COLORS, BGR

BG = "#101411"
SIDEBAR = "#171d19"
PANEL = "#1c241f"
PANEL_ALT = "#232d27"
ACCENT = "#72f000"
ACCENT_HOVER = "#5ec900"
TEXT = "#f4f7f2"
SUBTEXT = "#aab5ac"
FONT = "Segoe UI"


class ModernDemo(Demo):
    """Interface moderne séparée, branchée sur les mêmes méthodes backend."""

    def build_ui(self):
        self.title("Tricolor AI · Centre d’analyse du trafic")
        self.geometry("1680x1000")
        self.minsize(1280, 780)
        self.configure(fg_color=BG)
        self.grid_columnconfigure(0, minsize=255, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_columnconfigure(2, minsize=370, weight=0)
        self.grid_rowconfigure(1, weight=1)
        self.config_entries = []
        self.show_detection_labels = ctk.BooleanVar(value=self.safe_control_values().show_detection_labels)
        self.annotation_palette = ctk.StringVar(value=self.read_control_config().annotation_palette or ("rouge" if self.annotation_red.get() else "vert"))
        self.per_class_no_zone_annotations = True
        self.modern_line_labels = True
        self._selected_zone_original = None
        self._selected_line_original = None
        self._selected_standard_zone = None
        self._selected_trace_active = False
        self._last_loaded_profile = None
        self._video_refresh_job = None
        self._map_queue = queue.Queue()
        self._geocode_queue = queue.Queue()
        self._map_tiles = {}
        self._map_errors = {}
        self._map_images = []
        self._map_drag_origin = None
        self.map_zoom = 12
        self.map_center_lat = -4.325
        self.map_center_lon = 15.322
        self.map_location_path = self.config_path.parent / "camera_location.json"
        self._map_live_dir = Path(os.environ.get("TRICOLOR_MAP_LIVE_DIR", "/tmp/tricolor-map"))
        self._map_live_state_path = self._map_live_dir / "live.json"
        self._map_live_frame_path = self._map_live_dir / "frame.jpg"
        self._map_live_last_published = 0.0
        self.speed_calibrations_path = self.config_path.parent / "speed_calibrations.json"
        self.map_lat_var = ctk.StringVar(value="-4.325000")
        self.map_lon_var = ctk.StringVar(value="15.322000")
        self.map_search_var = ctk.StringVar(value="")
        self.map_search_choice = ctk.StringVar(value="Choisir un résultat")
        self._map_search_results = {}
        self._geocode_cache = {}
        self._last_geocode_request = 0.0
        self._load_camera_location()
        self._build_sidebar()
        self._build_workspace()
        self._build_dashboard()
        self._build_footer()
        self.apply_annotation_colors()
        self._refresh_zone_selector()
        self._refresh_recordings()
        self.after(250, self._drain_map_queue)
        self._schedule_recording_refresh()

    def _label(self, parent, text, size=12, weight="normal", color=TEXT, **kwargs):
        return ctk.CTkLabel(parent, text=text, font=(FONT, size, weight), text_color=color, **kwargs)

    def _build_sidebar(self):
        side = ctk.CTkFrame(self, fg_color=SIDEBAR, corner_radius=0, width=255)
        side.grid(row=0, column=0, rowspan=4, sticky="nsew")
        side.grid_propagate(False)
        brand = ctk.CTkFrame(side, fg_color="transparent")
        brand.pack(fill="x", padx=20, pady=(22, 25))
        mark = ctk.CTkFrame(brand, width=38, height=38, corner_radius=12, fg_color=ACCENT)
        mark.pack(side="left", padx=(0, 11))
        mark.pack_propagate(False)
        self._label(mark, "T", 22, "bold", color="#101411").place(relx=.5, rely=.5, anchor="center")
        brand_text = ctk.CTkFrame(brand, fg_color="transparent")
        brand_text.pack(side="left")
        self._label(brand_text, "TRICOLOR AI", 18, "bold").pack(anchor="w")
        self._label(brand_text, "CENTRE DE TRAFIC", 9, "bold", color=SUBTEXT).pack(anchor="w", pady=(2, 0))

        self._label(side, "SOURCE D’ANALYSE", 10, "bold", color=SUBTEXT).pack(anchor="w", padx=20, pady=(0, 8))
        data = ctk.CTkScrollableFrame(side, fg_color="transparent", corner_radius=0, height=455)
        data.pack(fill="x", padx=12)
        model_values = self.asset_names({".pt", ".onnx", ".engine"}) or [self.model_choice.get()]
        video_values = self.asset_names(VIDEO_EXTENSIONS)
        video_values.extend(discover_camera_sources())
        if os.environ.get("TRICOLOR_CAMERA_URL"):
            video_values.insert(0, "Caméra USB (direct)")
        video_values = video_values or [self.video_choice.get() or "Aucune vidéo"]
        zone_values = [NO_ZONES, *self.zone_profile_names()]
        self._selector(data, "Modèle d’inférence", self.model_choice, model_values, self.select_model)
        self._selector(data, "Vidéo ou caméra", self.video_choice, video_values, lambda _value: self.select_video_source())
        self._selector(data, "Profil de zones", self.zone_choice, zone_values, lambda _value: self.load_selected_zones())

        import_row = ctk.CTkFrame(data, fg_color="transparent")
        import_row.pack(fill="x", pady=(2, 8))
        for text, command in (
            ("Importer un modèle", self.open_model),
            ("Importer une vidéo", self.open_video),
            ("Importer un profil", self.open_zone_profile),
            ("Actualiser les caméras", lambda: self.refresh_media_choices(self.video_choice.get())),
        ):
            self._small_button(import_row, text, command).pack(fill="x", pady=3)

        ctk.CTkFrame(side, height=1, fg_color="#303b33").pack(fill="x", padx=18, pady=12)
        self._label(side, "APPARENCE", 10, "bold", color=SUBTEXT).pack(anchor="w", padx=20, pady=(0, 8))
        self._label(side, "Thème", 11, color=SUBTEXT).pack(anchor="w", padx=20)
        ctk.CTkSegmentedButton(
            side, values=["Sombre", "Clair", "Système"], command=self._change_appearance,
            selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
            unselected_color=PANEL_ALT, unselected_hover_color="#354239",
            text_color=TEXT, corner_radius=9,
        ).pack(fill="x", padx=18, pady=(5, 12))
        self._label(side, "Échelle de l’interface", 11, color=SUBTEXT).pack(anchor="w", padx=20)
        ctk.CTkOptionMenu(
            side, values=["90 %", "100 %", "110 %", "120 %"], command=self._change_scaling,
            fg_color=PANEL_ALT, button_color=ACCENT_HOVER, button_hover_color=ACCENT,
            text_color=TEXT, corner_radius=9,
        ).pack(fill="x", padx=18, pady=(5, 12))
        self._label(side, "Traitement local · CUDA / TensorRT", 10, color=SUBTEXT, wraplength=210, justify="left").pack(anchor="w", padx=20, pady=(8, 16))

    def _selector(self, parent, label, variable, values, command):
        block = ctk.CTkFrame(parent, fg_color="transparent")
        block.pack(fill="x", pady=(0, 12))
        self._label(block, label, 11, "bold", color=SUBTEXT).pack(anchor="w", pady=(0, 5))
        widget = ctk.CTkComboBox(
            block, variable=variable, values=values, command=command, state="readonly",
            height=36, corner_radius=9, fg_color=PANEL_ALT, border_color="#354239",
            button_color=PANEL_ALT, button_hover_color="#354239", text_color=TEXT,
            dropdown_fg_color=PANEL, dropdown_hover_color="#354239", dropdown_text_color=TEXT,
        )
        widget.pack(fill="x")
        if label == "Modèle d’inférence":
            self.model_menu = widget
        elif label == "Vidéo ou caméra":
            self.video_menu = widget
        else:
            self.zone_menu = widget

    def _small_button(self, parent, text, command):
        return ctk.CTkButton(
            parent, text=text, command=command, height=32, corner_radius=6,
            fg_color=PANEL_ALT, hover_color="#354239", text_color=TEXT,
            font=(FONT, 11, "bold"), anchor="w",
        )

    def _build_workspace(self):
        work = ctk.CTkFrame(self, fg_color="transparent")
        work.grid(row=0, column=1, rowspan=3, sticky="nsew", padx=(18, 10), pady=(16, 8))
        work.grid_columnconfigure(0, weight=1)
        work.grid_rowconfigure(2, weight=1)
        header = ctk.CTkFrame(work, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left")
        self._label(title_box, "Analyse du trafic", 25, "bold").pack(anchor="w")
        self._label(title_box, "Vision en temps réel · Suivi · Événements", 12, color=SUBTEXT).pack(anchor="w", pady=(3, 0))
        badges = ctk.CTkFrame(header, fg_color="transparent")
        badges.pack(side="right")
        self._badge(badges, self.backend_status, "#26352a").pack(side="left", padx=4)
        self._badge(badges, self.gpu_status, "#22331f", ACCENT).pack(side="left", padx=4)
        self._badge(badges, self.performance_status, "#26352a").pack(side="left", padx=4)

        actions = ctk.CTkFrame(work, fg_color=PANEL, corner_radius=14, height=62)
        actions.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        actions.grid_propagate(False)
        for column in range(6):
            actions.grid_columnconfigure(column, weight=1)
        specs = [
            ("Charger", self.load_selected_video, PANEL_ALT, TEXT),
            ("Parcourir le PC", self.open_video, PANEL_ALT, TEXT),
            ("Démarrer l’inférence", self.start, ACCENT, "#101411"),
            ("Pause", self.pause, PANEL_ALT, TEXT),
            ("Réinitialiser", self.reset, PANEL_ALT, TEXT),
            (self.record_button_text, self.toggle_recording, "#a82e32", TEXT),
        ]
        for column, (label, command, color, text_color) in enumerate(specs):
            kwargs = {"textvariable": label} if isinstance(label, ctk.StringVar) else {"text": label}
            ctk.CTkButton(
                actions, **kwargs, command=command, height=42, corner_radius=6,
                fg_color=color, hover_color=ACCENT_HOVER if color == ACCENT else "#354239",
                text_color=text_color, font=(FONT, 12, "bold"),
            ).grid(row=0, column=column, padx=6, pady=10, sticky="ew")

        video_card = ctk.CTkFrame(work, fg_color=PANEL, corner_radius=14)
        video_card.grid(row=2, column=0, sticky="nsew")
        video_card.grid_rowconfigure(1, weight=1)
        video_card.grid_columnconfigure(0, weight=1)
        video_header = ctk.CTkFrame(video_card, fg_color="transparent")
        video_header.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 8))
        self._label(video_header, "Flux vidéo", 14, "bold").pack(side="left")
        self._label(video_header, "Cliquez pour sélectionner un objet · Dessinez les zones et lignes", 10, color=SUBTEXT).pack(side="right")
        canvas_host = ctk.CTkFrame(video_card, fg_color="#090d0a", corner_radius=10)
        canvas_host.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 10))
        self.canvas = Canvas(canvas_host, bg="#090d0a", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True, padx=2, pady=2)
        self.canvas.bind("<Button-1>", self.handle_canvas_click)
        self.canvas.bind("<Button-3>", lambda _event: self.finish())
        self.canvas.bind("<Configure>", lambda _event: self.draw())
        self._build_zone_editor(video_card)

    def _badge(self, parent, variable, color, text_color=TEXT):
        return ctk.CTkLabel(parent, textvariable=variable, fg_color=color, text_color=text_color,
                            corner_radius=6, padx=11, pady=7, font=(FONT, 11, "bold"))

    def _build_zone_editor(self, parent):
        editor = ctk.CTkFrame(parent, fg_color=PANEL_ALT, corner_radius=8)
        editor.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 10))
        top = ctk.CTkFrame(editor, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(9, 3))
        self._label(top, "Éditeur de zones", 12, "bold").pack(side="left", padx=(0, 12))
        self._label(top, "Direction", 10, color=SUBTEXT).pack(side="left", padx=(0, 5))
        ctk.CTkSegmentedButton(top, variable=self.direction, values=list(DIRECTIONS), width=140,
                               selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
                               unselected_color=PANEL, unselected_hover_color="#354239",
                               corner_radius=6).pack(side="left", padx=(0, 12))
        self._label(top, "Type / sens ligne", 10, color=SUBTEXT).pack(side="left", padx=(0, 5))
        ctk.CTkSegmentedButton(top, variable=self.role, values=["in", "out"], width=104,
                               selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
                               unselected_color=PANEL, unselected_hover_color="#354239",
                               corner_radius=6).pack(side="left", padx=(0, 10))
        ctk.CTkCheckBox(top, text="Dessiner zone", variable=self.custom_zone_mode, command=self.toggle_custom_zone_mode,
                        fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=TEXT, corner_radius=5).pack(side="left", padx=4)
        ctk.CTkCheckBox(top, text="Tracer une ligne", variable=self.drawing_line, command=self.toggle_line_drawing,
                        fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=TEXT, corner_radius=5).pack(side="left", padx=4)
        ctk.CTkCheckBox(top, text="Alerte sens inverse", variable=self.line_wrong_way_enabled,
                        fg_color="#ed1c24", hover_color="#c81018", text_color=TEXT,
                        command=self._toggle_line_wrong_way_setting,
                        corner_radius=5).pack(side="left", padx=4)
        ctk.CTkEntry(top, textvariable=self.custom_zone_name, width=118, height=32, corner_radius=8,
                     placeholder_text="Nom de zone / ligne").pack(side="left", padx=(8, 4))
        self._label(top, "Arrêt ZN (s)", 10, color=SUBTEXT).pack(side="left", padx=(7, 4))
        ctk.CTkEntry(top, textvariable=self.stationary_threshold_var, width=58, height=32,
                     corner_radius=8, justify="center").pack(side="left")

        feature_row = ctk.CTkFrame(editor, fg_color="transparent")
        feature_row.pack(fill="x", padx=12, pady=(2, 1))
        self._label(feature_row, "Fonctions de la zone :", 10, color=SUBTEXT).pack(side="left", padx=(0, 8))
        ctk.CTkCheckBox(feature_row, text="Zone nommée (ZN) · suivi d’arrêt", variable=self.named_zone_enabled,
                        command=self._toggle_named_zone_feature, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                        text_color=TEXT, corner_radius=5).pack(side="left", padx=5)
        ctk.CTkCheckBox(feature_row, text="Zone interdite (ZT) · alerte de présence", variable=self.forbidden_zone_mode,
                        command=self._toggle_forbidden_zone_mode, fg_color="#ed1c24",
                        hover_color="#c81018", text_color=TEXT, corner_radius=5).pack(side="left", padx=5)

        threshold_row = ctk.CTkFrame(editor, fg_color="transparent")
        threshold_row.pack(fill="x", padx=12, pady=(2, 2))
        self._label(threshold_row, "Seuils de cette zone :", 10, color=SUBTEXT).pack(side="left", padx=(0, 8))
        self._label(threshold_row, "ZN · véhicules max", 10).pack(side="left", padx=(0, 4))
        ctk.CTkEntry(threshold_row, textvariable=self.zone_vehicle_threshold_var, width=54, height=28,
                     corner_radius=7, justify="center").pack(side="left", padx=(0, 12))
        self._label(threshold_row, "ZT · présence (s)", 10, color="#ff8b90").pack(side="left", padx=(0, 4))
        ctk.CTkEntry(threshold_row, textvariable=self.forbidden_threshold_var, width=54, height=28,
                     corner_radius=7, justify="center").pack(side="left", padx=(0, 10))
        self._label(threshold_row, "ZN · immobilité (s) réglée ci-dessus", 9, color=SUBTEXT).pack(side="left", padx=4)

        class_row = ctk.CTkFrame(editor, fg_color="transparent")
        class_row.pack(fill="x", padx=12, pady=(2, 1))
        self.zone_class_title = ctk.StringVar(value="Classes ZN · suivies")
        ctk.CTkLabel(class_row, textvariable=self.zone_class_title, font=(FONT, 10, "bold"),
                     text_color=SUBTEXT).pack(side="left", padx=(0, 8))
        self.zone_class_buttons = {}
        for class_name, display_name in (("car", "Voiture"), ("truck", "Camion"), ("motorcycle", "Moto"), ("person", "Personne"), ("bus", "Bus")):
            selected = ctk.BooleanVar(value=class_name in {"car", "motorcycle"})
            self.zone_class_buttons[class_name] = selected
            ctk.CTkCheckBox(class_row, text=display_name, variable=selected, fg_color=ACCENT,
                            hover_color=ACCENT_HOVER, text_color=TEXT, font=(FONT, 10),
                            corner_radius=5).pack(side="left", padx=5)

        forbidden_row = ctk.CTkFrame(editor, fg_color="transparent")
        forbidden_row.pack(fill="x", padx=12, pady=(1, 2))
        self.forbidden_class_title = ctk.StringVar(value="Classes ZT · interdites")
        ctk.CTkLabel(forbidden_row, textvariable=self.forbidden_class_title, font=(FONT, 10, "bold"),
                     text_color="#ff646b").pack(side="left", padx=(0, 8))
        self.forbidden_class_buttons = {}
        for class_name, display_name in (("car", "Voiture"), ("truck", "Camion"), ("motorcycle", "Moto"), ("person", "Personne"), ("bus", "Bus")):
            selected = ctk.BooleanVar(value=False)
            self.forbidden_class_buttons[class_name] = selected
            ctk.CTkCheckBox(forbidden_row, text=display_name, variable=selected, fg_color="#ed1c24",
                            hover_color="#c81018", text_color=TEXT, font=(FONT, 10),
                            corner_radius=5).pack(side="left", padx=5)
        ctk.CTkCheckBox(class_row, text="Crop au clic", variable=self.crop_click_enabled,
                        command=lambda: self.status.set("Cliquez sur un objet détecté pour afficher son crop." if self.crop_click_enabled.get() else "Crop par clic désactivé."),
                        fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=TEXT,
                        font=(FONT, 10), corner_radius=5).pack(side="left", padx=(12, 5))
        ctk.CTkCheckBox(class_row, text="Trajectoires", variable=self.show_traces,
                        command=lambda: self.status.set("Trajectoires affichées." if self.show_traces.get() else "Trajectoires masquées."),
                        fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=TEXT,
                        font=(FONT, 10), corner_radius=5).pack(side="left", padx=5)
        actions = ctk.CTkFrame(editor, fg_color="transparent")
        actions.pack(fill="x", padx=12, pady=(3, 9))
        actions.grid_columnconfigure(0, weight=1)
        self._label(actions, "Style", 10, color=SUBTEXT).grid(row=0, column=1, padx=(0, 3))
        ctk.CTkOptionMenu(
            actions, variable=self.annotation_style,
            values=["Aucun", "Actuelle", "Boîtes", "Boîtes arrondies", "Ellipses", "Points", "Triangles", "Icônes", "Carte de chaleur"],
            width=145, height=32, corner_radius=6, fg_color=PANEL,
            button_color=ACCENT_HOVER, button_hover_color=ACCENT, font=(FONT, 10),
        ).grid(row=0, column=2, padx=3, sticky="e")
        self.annotation_color_button = ctk.CTkButton(
            actions, textvariable=self.annotation_color_text, command=self.toggle_annotation_color,
            width=128, height=32, corner_radius=6, fg_color=ACCENT, hover_color=ACCENT_HOVER,
            text_color="#101411", font=(FONT, 10, "bold"),
        )
        self.annotation_color_button.grid(row=0, column=3, padx=3)
        buttons = [
            ("Terminer", self.finish, ACCENT, "#101411", 92),
            ("Sauvegarder", self.save, PANEL, TEXT, 100),
            ("Annuler", self.undo, PANEL, TEXT, 82),
            ("Effacer", self.clear, PANEL, TEXT, 76),
            ("Charger zones", self.load, PANEL, TEXT, 104),
        ]
        for column, (text, command, color, text_color, width) in enumerate(buttons, 4):
            ctk.CTkButton(actions, text=text, command=command, width=width, height=32, corner_radius=6,
                          fg_color=color, hover_color=ACCENT_HOVER if color == ACCENT else "#354239",
                          text_color=text_color, font=(FONT, 10, "bold")).grid(row=0, column=column, padx=3, sticky="e")
        manage = ctk.CTkFrame(editor, fg_color="transparent")
        manage.pack(fill="x", padx=12, pady=(0, 9))
        self._label(manage, "Élément à éditer", 10, color=SUBTEXT).pack(side="left", padx=(0, 6))
        self.edit_zone_menu = ctk.CTkComboBox(
            manage, values=["Aucun élément"], width=225, height=30, corner_radius=7,
            state="readonly", command=self._select_zone_to_edit,
        )
        self.edit_zone_menu.pack(side="left", padx=(0, 6))
        ctk.CTkButton(manage, text="Renommer", command=self._rename_selected_trace,
                      height=30, corner_radius=6, fg_color=PANEL, hover_color="#354239",
                      font=(FONT, 10, "bold")).pack(side="left", padx=3)
        ctk.CTkButton(manage, text="Effacer l’élément sélectionné", command=self._remove_selected_zone,
                      height=30, corner_radius=6, fg_color=PANEL, hover_color="#354239",
                      font=(FONT, 10, "bold")).pack(side="left", padx=3)
        ctk.CTkButton(manage, text="Sans zones", command=self._clear_all_zones,
                      height=30, corner_radius=6, fg_color=PANEL, hover_color="#354239",
                      font=(FONT, 10, "bold")).pack(side="left", padx=3)

    def _build_dashboard(self):
        panel = ctk.CTkFrame(self, fg_color=SIDEBAR, corner_radius=0)
        panel.grid(row=0, column=2, rowspan=4, sticky="nsew", padx=(8, 0))
        panel.grid_rowconfigure(1, weight=1)
        self._label(panel, "Supervision", 20, "bold").pack(anchor="w", padx=18, pady=(20, 12))
        self.dashboard_tabs = ctk.CTkTabview(
            panel, corner_radius=12, fg_color=PANEL,
            segmented_button_fg_color=PANEL_ALT,
            segmented_button_selected_color=ACCENT,
            segmented_button_selected_hover_color=ACCENT_HOVER,
            segmented_button_unselected_hover_color="#354239", text_color=TEXT,
        )
        self.dashboard_tabs.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        metrics_tab = self.dashboard_tabs.add("Métriques")
        alert_tab = self.dashboard_tabs.add("Alertes")
        settings_tab = self.dashboard_tabs.add("Réglages")
        map_tab = self.dashboard_tabs.add("Carte")
        videos_tab = self.dashboard_tabs.add("Vidéos")
        self._build_metrics_tab(metrics_tab)
        self._build_alert_tab(alert_tab)
        self._build_settings_tab(settings_tab)
        self._build_map_tab(map_tab)
        self._build_recordings_tab(videos_tab)

    def _build_metrics_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent", corner_radius=0)
        scroll.pack(fill="both", expand=True)
        self._label(scroll, "État par voie / zone", 13, "bold").pack(anchor="w", padx=5, pady=(8, 5))
        self.cards, self.card_frames, self.card_titles = {}, {}, {}
        for direction in DIRECTIONS:
            card = ctk.CTkFrame(scroll, fg_color=PANEL_ALT, corner_radius=11, border_width=1, border_color="#334239")
            card.pack(fill="x", padx=4, pady=4)
            title = ctk.CTkLabel(card, text=f"Voie {direction}", font=(FONT, 12, "bold"), text_color=ACCENT, anchor="w")
            title.pack(fill="x", padx=12, pady=(8, 1))
            content = ctk.CTkLabel(card, text="0 présents\nAttente moyenne : 0.0 s\nSortis : 0",
                                   font=(FONT, 11), text_color=TEXT, justify="left", anchor="w")
            content.pack(fill="x", padx=12, pady=(0, 8))
            self.card_frames[direction], self.card_titles[direction], self.cards[direction] = card, title, content
        self._label(scroll, "Comptage par ligne et par classe", 12, "bold").pack(anchor="w", padx=5, pady=(12, 4))
        self.line_dashboard = ctk.CTkFrame(scroll, fg_color="transparent")
        self.line_dashboard.pack(fill="x")
        self._chart(scroll, "Véhicules présents", "activity_chart", 112)
        self._chart(scroll, "Temps maximal dans la zone", "wait_chart", 112)
        self.crossed_label = self._label(scroll, "Véhicules ayant traversé : 0", 11, "bold", color=ACCENT)
        self.crossed_label.pack(anchor="w", padx=5, pady=(10, 3))
        self.traversal_label = self._label(scroll, "Temps moyen de traversée : 0.0 s", 11, "bold")
        self.traversal_label.pack(anchor="w", padx=5, pady=(0, 4))
        self._chart(scroll, "Durée des traversées", "traversal_chart", 112)
        self.congestion_label = self._label(scroll, "État des zones : normal", 10, "bold",
                                             color=ACCENT, wraplength=310, justify="left")
        self.congestion_label.pack(anchor="w", padx=5, pady=(8, 3))
        self._chart(scroll, "Performance d’inférence", "performance_chart", 90)
        self._label(scroll, "Matrice entrée → sortie", 12, "bold").pack(anchor="w", padx=5, pady=(10, 4))
        table = ctk.CTkFrame(scroll, fg_color=PANEL_ALT, corner_radius=9)
        table.pack(fill="x", padx=3, pady=(0, 10))
        self.cells = {}
        for j, col in enumerate(("", *DIRECTIONS)):
            self._label(table, col, 10, "bold", color=SUBTEXT, width=34 if col else 24).grid(row=0, column=j, padx=1, pady=3)
        for i, origin in enumerate(DIRECTIONS, 1):
            self._label(table, origin, 10, "bold", color=COLORS[origin], width=24).grid(row=i, column=0)
            for j, dest in enumerate(DIRECTIONS, 1):
                cell = ctk.CTkLabel(table, text="0", width=34, fg_color=PANEL, corner_radius=5, font=(FONT, 10))
                cell.grid(row=i, column=j, padx=2, pady=2)
                self.cells[(origin, dest)] = cell

    def _chart(self, parent, title, attribute, height):
        block = ctk.CTkFrame(parent, fg_color="transparent")
        block.pack(fill="x", pady=(9, 0))
        self._label(block, title, 11, "bold").pack(anchor="w", padx=5, pady=(0, 4))
        canvas = Canvas(block, height=height, bg="#111713", highlightthickness=0)
        canvas.pack(fill="x", padx=3)
        setattr(self, attribute, canvas)

    def _build_alert_tab(self, tab):
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent", corner_radius=0)
        scroll.pack(fill="both", expand=True)
        self._label(scroll, "Véhicule immobilisé", 14, "bold").pack(anchor="w", padx=4, pady=(10, 4))
        self._label(scroll, "Une alerte est déclenchée après confirmation de l’arrêt. Un rappel suit tant que l’objet reste immobile.",
                    11, color=SUBTEXT, wraplength=310, justify="left").pack(anchor="w", padx=4, pady=(0, 10))
        panel = ctk.CTkFrame(scroll, fg_color=PANEL_ALT, corner_radius=10)
        panel.pack(fill="x", padx=3, pady=4)
        ctk.CTkSwitch(panel, text="Rappels automatiques Telegram", variable=self.telegram_alerts_enabled,
                      command=self.save_control_config, progress_color=ACCENT, button_color=TEXT,
                      button_hover_color=ACCENT_HOVER, font=(FONT, 11, "bold")).pack(anchor="w", padx=12, pady=12)
        ctk.CTkButton(panel, text="Envoyer une alerte manuelle", command=self.send_manual_stop_alert,
                      fg_color="#d83a3e", hover_color="#b72b30", height=38, corner_radius=6,
                      font=(FONT, 11, "bold")).pack(fill="x", padx=10, pady=(0, 12))
        self._entry_row(panel, "Délai avant alerte", self.stationary_alert_delay_var, "s")
        self._entry_row(panel, "Intervalle des rappels", self.telegram_reminder_interval_var, "s")
        self._label(panel, "Localisation de la caméra", 11, color=SUBTEXT).pack(anchor="w", padx=10, pady=(9, 4))
        ctk.CTkEntry(panel, textvariable=self.camera_location_var, height=36, corner_radius=8,
                     placeholder_text="Ex. Boulevard du 30 Juin, sens centre-ville").pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkButton(panel, text="Enregistrer les réglages d’alerte", command=self.save_control_config,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#101411",
                      height=35, corner_radius=6, font=(FONT, 11, "bold")).pack(fill="x", padx=10, pady=(0, 8))
        self._label(panel, "Un seuil défini sur une zone reste prioritaire.", 10, color=SUBTEXT,
                    wraplength=290, justify="left").pack(anchor="w", padx=10, pady=(0, 5))
        ctk.CTkLabel(panel, textvariable=self.telegram_status_var, font=(FONT, 10), text_color=TEXT,
                     wraplength=300, justify="left", anchor="w").pack(fill="x", padx=10, pady=(4, 12))

    def _build_settings_tab(self, tab):
        speed_panel = ctk.CTkFrame(tab, fg_color=PANEL_ALT, corner_radius=10)
        speed_panel.pack(fill="x", padx=8, pady=(8, 4))
        speed_header = ctk.CTkFrame(speed_panel, fg_color="transparent")
        speed_header.pack(fill="x", padx=10, pady=(7, 2))
        self._label(speed_header, "Vitesse des véhicules", 13, "bold").pack(side="left", anchor="w")
        self.speed_status_var = ctk.StringVar(value=self._speed_status_text())
        self._label(speed_header, "km/h", 11, "bold", color=ACCENT).pack(side="right")
        self.speed_metrics_var = ctk.StringVar(value="Vitesses calculées : désactivées ou calibrage requis")
        speed_controls = ctk.CTkFrame(speed_panel, fg_color="transparent")
        speed_controls.pack(fill="x", padx=8, pady=(0, 2))
        ctk.CTkSwitch(speed_controls, text="Afficher les labels de classe", variable=self.show_detection_labels,
                      progress_color=ACCENT, button_color=TEXT, button_hover_color=ACCENT_HOVER,
                      font=(FONT, 11, "bold")).pack(side="left", padx=(2, 10), pady=4)
        ctk.CTkSwitch(speed_controls, text="Afficher la vitesse estimée", variable=self.show_speed_labels,
                      progress_color=ACCENT, button_color=TEXT, button_hover_color=ACCENT_HOVER,
                      command=self._toggle_speed_labels,
                      font=(FONT, 11, "bold")).pack(side="left", padx=2, pady=4)
        calibration_row = ctk.CTkFrame(speed_panel, fg_color="transparent")
        calibration_row.pack(fill="x", padx=10, pady=(0, 3))
        self._label(calibration_row, "Surface mesurée (m) :", 10, color=SUBTEXT).pack(side="left", padx=(0, 4))
        ctk.CTkEntry(calibration_row, textvariable=self.speed_width_var, width=48, height=28,
                     corner_radius=6, justify="center", placeholder_text="largeur").pack(side="left", padx=2)
        ctk.CTkEntry(calibration_row, textvariable=self.speed_length_var, width=48, height=28,
                     corner_radius=6, justify="center", placeholder_text="longueur").pack(side="left", padx=2)
        ctk.CTkButton(calibration_row, text="Calibrer · 4 clics", command=self.start_speed_calibration,
                      fg_color=PANEL, hover_color=ACCENT_HOVER, corner_radius=7,
                      height=28, font=(FONT, 10)).pack(side="left", padx=(5, 8))
        ctk.CTkLabel(speed_panel, textvariable=self.speed_status_var, font=(FONT, 10), text_color=SUBTEXT,
                     anchor="w", justify="left", wraplength=330).pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkLabel(speed_panel, textvariable=self.speed_metrics_var, font=(FONT, 10, "bold"), text_color=ACCENT,
                     anchor="w", justify="left", wraplength=330).pack(fill="x", padx=12, pady=(0, 9))

        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent", corner_radius=0)
        scroll.pack(fill="both", expand=True)
        self._label(scroll, "Détection", 14, "bold").pack(anchor="w", padx=4, pady=(10, 4))
        conf_panel = ctk.CTkFrame(scroll, fg_color=PANEL_ALT, corner_radius=10)
        conf_panel.pack(fill="x", padx=3, pady=4)
        self._label(conf_panel, "Seuil de confiance", 11, "bold").pack(anchor="w", padx=12, pady=(12, 4))
        slider_var = ctk.DoubleVar(value=float(self.confidence_var.get()))
        slider_row = ctk.CTkFrame(conf_panel, fg_color="transparent")
        slider_row.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkSlider(slider_row, from_=0.01, to=1, number_of_steps=99, variable=slider_var,
                      progress_color=ACCENT, button_color=ACCENT, button_hover_color=ACCENT_HOVER,
                      command=lambda value: self.confidence_var.set(f"{value:.2f}")).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkEntry(slider_row, textvariable=self.confidence_var, width=62, height=32,
                     corner_radius=8, justify="center").pack(side="right")
        self._label(conf_panel, "Classes à détecter", 11, "bold").pack(anchor="w", padx=12, pady=(4, 5))
        for class_name, display_name in (("car", "Voitures"), ("truck", "Camions"), ("motorcycle", "Motos"), ("person", "Personnes"), ("bus", "Bus")):
            ctk.CTkCheckBox(conf_panel, text=display_name, variable=self.class_selection[class_name],
                            fg_color=ACCENT, hover_color=ACCENT_HOVER, corner_radius=5,
                            font=(FONT, 11)).pack(anchor="w", padx=12, pady=4)
        self._label(scroll, "Règles de congestion", 14, "bold").pack(anchor="w", padx=4, pady=(14, 4))
        congestion_panel = ctk.CTkFrame(scroll, fg_color=PANEL_ALT, corner_radius=10)
        congestion_panel.pack(fill="x", padx=3, pady=4)
        self._entry_row(congestion_panel, "Seuil véhicules caméra", self.camera_vehicle_threshold_var, "véh.")
        self._label(congestion_panel, "Jaune à 80 % du seuil, rouge au-delà. Une zone nommée peut définir son propre maximum ; une zone interdite garde son délai de présence séparé.",
                    10, color=SUBTEXT, wraplength=320, justify="left").pack(fill="x", padx=12, pady=(3, 9))
        self._label(scroll, "Style d’annotation", 14, "bold").pack(anchor="w", padx=4, pady=(14, 4))
        self.annotation_menu = ctk.CTkOptionMenu(
            scroll, variable=self.annotation_style,
            values=["Aucun", "Actuelle", "Boîtes", "Boîtes arrondies", "Ellipses", "Points", "Triangles", "Icônes", "Carte de chaleur"],
            fg_color=PANEL_ALT, button_color=ACCENT_HOVER, button_hover_color=ACCENT,
            corner_radius=9, height=36,
        )
        self.annotation_menu.pack(fill="x", padx=4, pady=(0, 8))
        self._label(scroll, "Couleurs sans zones", 13, "bold").pack(anchor="w", padx=4, pady=(6, 4))
        self._label(scroll, "Voiture : couleur globale · camion : jaune · moto : orange · personne : bleu · bus : violet",
                    10, color=SUBTEXT, wraplength=320, justify="left").pack(anchor="w", padx=5, pady=(0, 6))
        self._label(scroll, "Configuration adaptative", 14, "bold").pack(anchor="w", padx=4, pady=(12, 4))
        config = ctk.CTkFrame(scroll, fg_color=PANEL_ALT, corner_radius=10)
        config.pack(fill="x", padx=3, pady=4)
        for label, variable, unit in (
            ("Véhicules max / zone", self.max_vehicles_var, "véh."),
            ("Attente maximale", self.max_wait_var, "s"),
            ("Vert minimum", self.min_green_var, "s"),
            ("Vert maximum", self.max_green_var, "s"),
            ("Temps jaune", self.yellow_time_var, "s"),
            ("Rouge intégral", self.all_red_time_var, "s"),
        ):
            self._entry_row(config, label, variable, unit, collect=True)
        ctk.CTkButton(config, text="Enregistrer la configuration", command=self.save_control_config,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#101411",
                      corner_radius=6, height=36, font=(FONT, 11, "bold")).pack(fill="x", padx=10, pady=10)
        self._label(scroll, "Aperçu du carrefour", 14, "bold").pack(anchor="w", padx=4, pady=(14, 4))
        self._draw_intersection_diagram(scroll)
        self._label(scroll, "Phases illustrées : ETWT · NTST · ELWL · NLSL. Cet aperçu ne commande pas directement les feux.",
                    10, color=SUBTEXT, wraplength=320, justify="left").pack(anchor="w", padx=5, pady=(5, 12))

    def _entry_row(self, parent, title, variable, unit, collect=False):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=4)
        self._label(row, title, 10 if collect else 11, color=SUBTEXT if collect else TEXT).pack(side="left", fill="x", expand=True, anchor="w")
        entry = ctk.CTkEntry(row, textvariable=variable, width=74, height=30, corner_radius=7, justify="center")
        entry.pack(side="right", padx=(5, 5))
        self._label(row, unit, 10, color=SUBTEXT).pack(side="right")
        if collect:
            self.config_entries.append(entry)
        return entry

    def _draw_intersection_diagram(self, parent):
        card = ctk.CTkFrame(parent, fg_color=PANEL_ALT, corner_radius=10)
        card.pack(fill="x", padx=3, pady=4)
        self._label(card, "Phases de circulation", 11, "bold").pack(anchor="w", padx=12, pady=(10, 4))
        canvas = Canvas(card, height=180, bg="#151a17", highlightthickness=0)
        self.intersection_canvas = canvas
        canvas.pack(fill="x", padx=10, pady=(0, 8))
        canvas.bind("<Configure>", lambda event: self._paint_intersection(canvas, event.width, event.height))
        self.phase_choice = ctk.StringVar(value="ETWT")
        ctk.CTkSegmentedButton(card, variable=self.phase_choice, values=["ETWT", "NTST", "ELWL", "NLSL"],
                               selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
                               unselected_color=PANEL, unselected_hover_color="#354239",
                               corner_radius=8).pack(fill="x", padx=10, pady=(0, 10))

    def _paint_intersection(self, canvas, width, height):
        canvas.delete("all")
        cx, cy = width / 2, height / 2
        rw, rh = min(105, width * .24), min(45, height * .28)
        canvas.create_rectangle(cx-rw, 0, cx+rw, height, fill="#303832", outline="")
        canvas.create_rectangle(0, cy-rh, width, cy+rh, fill="#303832", outline="")
        for offset in (-rw/2, rw/2):
            canvas.create_line(cx+offset, 0, cx+offset, cy-rh, fill="#7c877f", dash=(7, 8), width=2)
            canvas.create_line(cx+offset, cy+rh, cx+offset, height, fill="#7c877f", dash=(7, 8), width=2)
        for offset in (-rh/2, rh/2):
            canvas.create_line(0, cy+offset, cx-rw, cy+offset, fill="#7c877f", dash=(7, 8), width=2)
            canvas.create_line(cx+rw, cy+offset, width, cy+offset, fill="#7c877f", dash=(7, 8), width=2)
        canvas.create_text(cx, 15, text="NORD", fill=TEXT, font=(FONT, 9, "bold"))
        canvas.create_text(cx, height-12, text="SUD", fill=TEXT, font=(FONT, 9, "bold"))
        canvas.create_text(18, cy, text="O", fill=TEXT, font=(FONT, 9, "bold"))
        canvas.create_text(width-18, cy, text="E", fill=TEXT, font=(FONT, 9, "bold"))
        canvas.create_line(10, cy-rh-6, cx-rw-8, cy-rh-6, fill=self._accent_hex(), width=3, arrow="last")
        canvas.create_line(cx+rw+8, cy+rh+6, width-10, cy+rh+6, fill=self._accent_hex(), width=3, arrow="last")

    def _build_footer(self):
        footer = ctk.CTkFrame(self, fg_color=BG, corner_radius=0, height=34)
        footer.grid(row=3, column=1, sticky="ew", padx=18, pady=(0, 7))
        footer.grid_propagate(False)
        self._label(footer, "●", 10, "bold", color=ACCENT).pack(side="left", padx=(2, 7))
        self._label(footer, "État", 10, "bold", color=SUBTEXT).pack(side="left")
        ctk.CTkLabel(footer, textvariable=self.status, font=(FONT, 10), text_color=TEXT, anchor="w").pack(side="left", fill="x", expand=True, padx=8)

    # ── Camera location map ──────────────────────────────────────────
    def _load_camera_location(self):
        try:
            state = json.loads(self.map_location_path.read_text(encoding="utf-8"))
            lat, lon = float(state["latitude"]), float(state["longitude"])
            if -85.0511 <= lat <= 85.0511 and -180 <= lon <= 180:
                self.map_center_lat, self.map_center_lon = lat, lon
                self.map_lat_var.set(f"{lat:.6f}")
                self.map_lon_var.set(f"{lon:.6f}")
                place = str(state.get("place", "")).strip()
                self.camera_location_var.set(self._telegram_location(place, lat, lon))
        except (OSError, ValueError, KeyError, json.JSONDecodeError, TypeError):
            pass

    @staticmethod
    def _telegram_location(place, lat, lon):
        coords = f"GPS {lat:.6f}, {lon:.6f}"
        return f"{place} · {coords}" if place else coords

    def _build_map_tab(self, tab):
        frame = ctk.CTkFrame(tab, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=4, pady=4)
        self._label(frame, "Position de la caméra", 14, "bold").pack(anchor="w", pady=(7, 2))
        self._label(frame, "Cliquez sur la carte pour placer le repère. Les coordonnées sont ajoutées aux alertes Telegram.",
                    10, color=SUBTEXT, wraplength=300, justify="left").pack(anchor="w", pady=(0, 8))
        search_row = ctk.CTkFrame(frame, fg_color="transparent")
        search_row.pack(fill="x", pady=(0, 5))
        search_entry = ctk.CTkEntry(search_row, textvariable=self.map_search_var, height=32, corner_radius=7,
                                    placeholder_text="Avenue, quartier ou lieu à Kinshasa")
        search_entry.pack(side="left", fill="x", expand=True, padx=(0, 5))
        search_entry.bind("<Return>", lambda _event: self._search_map_place())
        ctk.CTkButton(search_row, text="Rechercher", command=self._search_map_place, width=88,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#101411",
                      height=32, corner_radius=6, font=(FONT, 10, "bold")).pack(side="right")
        result_row = ctk.CTkFrame(frame, fg_color="transparent")
        result_row.pack(fill="x", pady=(0, 5))
        self.map_search_menu = ctk.CTkOptionMenu(
            result_row, variable=self.map_search_choice, values=["Choisir un résultat"],
            fg_color=PANEL, button_color=PANEL, button_hover_color="#354239",
            dropdown_fg_color=PANEL_ALT, text_color=TEXT, corner_radius=6, height=30,
            dynamic_resizing=False,
        )
        self.map_search_menu.pack(side="left", fill="x", expand=True, padx=(0, 5))
        ctk.CTkButton(result_row, text="Centrer", command=self._center_selected_map_result,
                      width=70, fg_color=PANEL, hover_color="#354239", text_color=TEXT,
                      height=30, corner_radius=6, font=(FONT, 10)).pack(side="right")
        self.map_canvas = Canvas(frame, bg="#18211c", highlightthickness=0, cursor="crosshair", height=260)
        self.map_canvas.pack(fill="both", expand=True)
        self.map_canvas.bind("<Configure>", lambda _event: self._draw_map())
        self.map_canvas.bind("<Button-1>", self._map_click)
        self.map_canvas.bind("<ButtonPress-3>", self._map_drag_start)
        self.map_canvas.bind("<B3-Motion>", self._map_drag)
        self.map_canvas.bind("<MouseWheel>", self._map_wheel)
        controls = ctk.CTkFrame(frame, fg_color=PANEL_ALT, corner_radius=8)
        controls.pack(fill="x", pady=(8, 5))
        ctk.CTkButton(controls, text="−", width=34, command=lambda: self._change_map_zoom(-1),
                      fg_color=PANEL, hover_color="#354239", corner_radius=6).pack(side="left", padx=5, pady=5)
        ctk.CTkButton(controls, text="+", width=34, command=lambda: self._change_map_zoom(1),
                      fg_color=PANEL, hover_color="#354239", corner_radius=6).pack(side="left", padx=2, pady=5)
        ctk.CTkButton(controls, text="Kinshasa", command=self._map_reset_kinshasa, width=80,
                      fg_color=PANEL, hover_color="#354239", corner_radius=6).pack(side="right", padx=5, pady=5)
        row = ctk.CTkFrame(frame, fg_color="transparent")
        row.pack(fill="x", pady=(2, 2))
        self._label(row, "Latitude", 10, color=SUBTEXT).pack(side="left")
        latitude_entry = ctk.CTkEntry(row, textvariable=self.map_lat_var, width=95, height=30, corner_radius=7)
        latitude_entry.pack(side="left", padx=(4, 8))
        self._label(row, "Longitude", 10, color=SUBTEXT).pack(side="left")
        longitude_entry = ctk.CTkEntry(row, textvariable=self.map_lon_var, width=95, height=30, corner_radius=7)
        longitude_entry.pack(side="left", padx=4)
        latitude_entry.bind("<Return>", lambda _event: self._center_map_coordinates())
        longitude_entry.bind("<Return>", lambda _event: self._center_map_coordinates())
        ctk.CTkButton(row, text="Centrer / pointer", command=self._center_map_coordinates, width=105,
                      fg_color=PANEL, hover_color="#354239", text_color=TEXT,
                      height=30, corner_radius=6, font=(FONT, 9, "bold")).pack(side="right", padx=(3, 0))
        ctk.CTkButton(frame, text="Enregistrer la position caméra", command=self._save_camera_location,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#101411",
                      height=34, corner_radius=6, font=(FONT, 10, "bold")).pack(fill="x", pady=(5, 4))
        self._label(frame, "Carte © OpenStreetMap contributors · clic gauche : position · clic droit : déplacer · molette : zoom",
                    9, color=SUBTEXT, wraplength=310, justify="left").pack(anchor="w", pady=(2, 4))
        self.after(500, self._draw_map)

    def _search_map_place(self):
        query = self.map_search_var.get().strip()
        if len(query) < 3:
            self.status.set("Saisissez au moins 3 caractères pour rechercher une avenue ou un lieu.")
            return
        normalized = query.casefold()
        if normalized in self._geocode_cache:
            self._show_geocode_results(normalized, self._geocode_cache[normalized], None)
            return
        now = time.monotonic()
        if now - self._last_geocode_request < 1.0:
            self.status.set("Patientez une seconde avant une nouvelle recherche de lieu.")
            return
        self._last_geocode_request = now
        self.status.set(f"Recherche de lieu : {query}…")
        threading.Thread(target=self._geocode_place, args=(query, normalized), daemon=True).start()

    def _geocode_place(self, query, cache_key):
        search_query = query
        if "kinshasa" not in query.casefold() and "rd congo" not in query.casefold():
            search_query = f"{query}, Kinshasa, Democratic Republic of the Congo"
        url = (
            "https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5"
            "&addressdetails=1&accept-language=fr&q=" + quote(search_query)
        )
        try:
            request = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "TrafficAI-LocalCamera/1.0 (manual camera location search)",
                    "Accept": "application/json",
                },
            )
            with urllib.request.urlopen(request, timeout=12) as response:
                results = json.loads(response.read().decode("utf-8"))
            parsed = []
            for result in results:
                lat, lon = float(result["lat"]), float(result["lon"])
                label = str(result.get("display_name", query)).strip()
                if -85.0511 <= lat <= 85.0511 and -180 <= lon <= 180:
                    parsed.append({"label": label, "latitude": lat, "longitude": lon})
            self._geocode_queue.put((cache_key, parsed, None))
        except (OSError, urllib.error.URLError, TimeoutError, ValueError, KeyError, json.JSONDecodeError) as exc:
            self._geocode_queue.put((cache_key, [], str(exc)))

    def _show_geocode_results(self, cache_key, results, error):
        if error:
            self.status.set(f"Recherche impossible : vérifiez la connexion Internet ({error}).")
            return
        if not results:
            self.status.set("Aucun lieu trouvé. Essayez avec l’avenue, le quartier et Kinshasa.")
            self._map_search_results = {}
            self.map_search_choice.set("Aucun résultat")
            self.map_search_menu.configure(values=["Aucun résultat"])
            return
        self._geocode_cache[cache_key] = results
        labels = []
        self._map_search_results = {}
        for index, result in enumerate(results, 1):
            short_label = result["label"]
            if len(short_label) > 68:
                short_label = short_label[:65] + "…"
            option = f"{index}. {short_label}"
            labels.append(option)
            self._map_search_results[option] = result
        self.map_search_menu.configure(values=labels)
        self.map_search_choice.set(labels[0])
        self._apply_map_search_result(labels[0])

    def _center_selected_map_result(self):
        self._apply_map_search_result(self.map_search_choice.get())

    def _apply_map_search_result(self, choice):
        result = self._map_search_results.get(choice)
        if not result:
            self.status.set("Choisissez d’abord un lieu dans les résultats de recherche.")
            return
        self._set_camera_map_location(result["latitude"], result["longitude"], result["label"])

    def _center_map_coordinates(self):
        try:
            lat = float(self.map_lat_var.get().replace(",", "."))
            lon = float(self.map_lon_var.get().replace(",", "."))
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError
        except ValueError:
            self.status.set("Coordonnées invalides : latitude −90…90, longitude −180…180.")
            return
        place = self.camera_location_var.get().strip()
        if " · GPS " in place:
            place = place.split(" · GPS ", 1)[0]
        elif place.startswith("GPS "):
            place = ""
        self._set_camera_map_location(lat, lon, place)

    def _set_camera_map_location(self, lat, lon, place=""):
        self.map_center_lat, self.map_center_lon = float(lat), float(lon)
        self.map_zoom = max(self.map_zoom, 16)
        self.map_lat_var.set(f"{lat:.6f}")
        self.map_lon_var.set(f"{lon:.6f}")
        self.camera_location_var.set(str(place).strip()[:150])
        self._save_camera_location()

    def map_capacity_evidence(self, vehicles: int, threshold: int, zones: list[dict]) -> list[dict]:
        """Keep one annotated frame for each currently saturated scope."""
        key = (str(self.source or ""), (getattr(self, "journal_session", None) or {}).get("id"))
        if getattr(self, "_capacity_evidence_source", None) != key:
            self._capacity_evidence_source = key
            self._capacity_evidence = {}
        saturated = {}
        if vehicles >= threshold:
            saturated[("capacity-frame", "Image entière")] = (vehicles, threshold)
        for zone in zones:
            if (zone.get("named") or zone.get("parking")) and zone["present"] >= zone["capacity"]:
                kind = "capacity-parking" if zone.get("parking") else "capacity-zone"
                saturated[(kind, zone["name"])] = (zone["present"], zone["capacity"])
        self._capacity_evidence = {
            scope: filename for scope, filename in self._capacity_evidence.items() if scope in saturated
        }
        pending = saturated.keys() - self._capacity_evidence.keys()
        if pending and self.running and self.frame is not None:
            directory = Path(os.environ.get("TRICOLOR_EXPORT_DIR", "/exports")) / "alertes"
            filename = f"congestion_{time.time_ns()}.jpg"
            try:
                directory.mkdir(parents=True, exist_ok=True)
                frame = self.render_zones(self.frame.copy())
                if backend.cv2.imwrite(str(directory / filename), frame):
                    clip_path = (directory / filename).with_suffix(".mp4")
                    self.clip_pending[clip_path] = (self.clip_slot - 80, self.clip_slot + 80)
                else:
                    filename = None
            except (OSError, backend.cv2.error):
                filename = None
                backend.LOGGER.exception("Capture de congestion indisponible")
            for scope in pending:
                self._capacity_evidence[scope] = filename
                present, capacity = saturated[scope]
                self.journal_event("alert", {"type": scope[0], "zone": scope[1], "present": present,
                                             "event_key": f"{scope[0]}:{scope[1]}:{filename}",
                                             "capacity": capacity, "image_file": filename,
                                             "video_file": clip_path.name if filename else None})
        return [
            {"kind": kind, "zone": name, "image": self._capacity_evidence.get((kind, name)),
             "present": present, "capacity": capacity}
            for (kind, name), (present, capacity) in saturated.items()
        ]

    def _publish_map_snapshot(self):
        """Publish only the latest annotated frame and aggregate metrics for the map page."""
        now = time.monotonic()
        if now - self._map_live_last_published < 1.0 or self.frame is None:
            return
        self._map_live_last_published = now
        try:
            self._map_live_dir.mkdir(parents=True, exist_ok=True)
            frame = self.frame
            height, width = frame.shape[:2]
            scale = min(1.0, 720 / max(width, height))
            if scale < 1.0:
                frame = cv2.resize(frame, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
            ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 72])
            if ok:
                temporary_frame = self._map_live_frame_path.with_suffix(".tmp.jpg")
                temporary_frame.write_bytes(encoded.tobytes())
                temporary_frame.replace(self._map_live_frame_path)

            tracked = self.tracked_for_click
            class_counts = {}
            speeds = []
            if tracked is not None and tracked.class_id is not None and self.model is not None:
                names = getattr(self.model, "names", {})
                aliases = {"truck": "camion", "motorcycle": "moto", "motorbike": "moto", "bike": "moto", "person": "person"}
                for class_id in tracked.class_id:
                    name = names.get(int(class_id), str(class_id)) if isinstance(names, dict) else names[int(class_id)]
                    name = aliases.get(str(name).lower(), str(name).lower())
                    class_counts[name] = class_counts.get(name, 0) + 1
                if tracked.tracker_id is not None:
                    for track_id in tracked.tracker_id:
                        speed = self.track_speeds.get(int(track_id))
                        if speed and speed[1] == "km/h":
                            speeds.append(round(float(speed[0]), 1))

            line_metrics = []
            for name, counter in self.line_counters.items():
                line_metrics.append({
                    "name": name,
                    "in": self.class_counts(counter.in_count_per_class),
                    "out": self.class_counts(counter.out_count_per_class),
                })
            config = self.safe_control_values()
            zone_metrics = [
                {
                    "name": name,
                    "present": int(metrics.vehicle_count),
                    "capacity": int(self.zone_vehicle_thresholds.get(name, config.max_vehicles)),
                    "max_dwell_s": round(float(metrics.max_dwell_seconds), 1),
                    "named": name in self.named_zone_names,
                    "forbidden": name in self.forbidden_zone_names,
                    "forbidden_threshold_s": round(float(self.forbidden_threshold(name)), 1),
                    "forbidden_count": sum(1 for alert in self.forbidden_zone_alerts.values() if alert.get("zone") == name),
                }
                for name, metrics in self.custom_zone_metrics.items()
            ]
            zone_metrics.extend({
                "name": name,
                "parking": True,
                "named": False,
                "present": len(self.parking_active.get(name, {})),
                "capacity": self.parking_capacity(name),
            } for name in sorted(self.parking_zones))
            place = self.camera_location_var.get().strip()
            if " · GPS " in place:
                place = place.split(" · GPS ", 1)[0]
            try:
                latitude = float(self.map_lat_var.get().replace(",", "."))
                longitude = float(self.map_lon_var.get().replace(",", "."))
            except (ValueError, AttributeError):
                latitude, longitude = -4.325, 15.322
            incidents = []
            for kind, events in (
                ("stop", self.stationary_alerts),
                ("warning", self.forbidden_zone_alerts),
                ("wrong_way", self.line_wrong_way_alerts),
                ("wait", self.zone_wait_alerts),
                ("slowdown", self.slowdowns.alerts),
            ):
                for key, event in events.items():
                    event_key = str(event.get("event_key", key))
                    incidents.append({
                        "id": event_key,
                        "kind": "zone-approach" if event.get("type") == "APPROCHE ZONE INTERDITE" else kind,
                        "zone": str(event.get("zone") or event.get("line") or ""),
                        "class": str(event.get("class") or ""),
                        "seconds": round(float(event.get("seconds") or 0), 1),
                        "timestamp": event.get("timestamp"),
                        "distance_m": event.get("distance_m"),
                        "distance_threshold_px": event.get("distance_threshold_px"),
                        "image": event.get("image_file") or self.event_snapshot_files.get(event_key),
                    })
            vehicles = sum(count for name, count in class_counts.items()
                           if backend.canonical_class_name(name) in backend.VEHICLES)
            capacity_events = self.map_capacity_evidence(
                vehicles, int(config.camera_vehicle_threshold), zone_metrics
            )
            self.latest_capacity_events = (str(self.source or ""), capacity_events)
            incidents.extend(capacity_events)
            payload = {
                "camera": Path(str(self.source or "Caméra active")).name,
                "camera_id": os.environ.get("TRICOLOR_ANALYSIS_CAMERA_ID") or getattr(self, "telegram_camera_id", None),
                "source": str(self.source or ""),
                "place": place,
                "latitude": latitude,
                "longitude": longitude,
                "active": bool(self.running),
                "updated_at": time.time(),
                "camera_vehicle_threshold": int(config.camera_vehicle_threshold),
                "vehicles": vehicles,
                "objects": int(len(tracked)) if tracked is not None else 0,
                "classes": class_counts,
                "stops": int(len(self.stationary_alerts)),
                "forbidden_alerts": sum(event.get("type") != "APPROCHE ZONE INTERDITE" for event in self.forbidden_zone_alerts.values()),
                "forbidden_approaches": sum(event.get("type") == "APPROCHE ZONE INTERDITE" for event in self.forbidden_zone_alerts.values()),
                "wrong_way_alerts": int(len(self.line_wrong_way_alerts)),
                "zone_wait_alerts": len(self.zone_wait_alerts),
                "slowdown_alerts": len(self.slowdowns.alerts),
                "incidents": incidents,
                "fps": round(float(self.processing_fps), 1),
                "gpu": int(self.gpu_util),
                "speeds_kmh": speeds,
                "lines": line_metrics,
                "zones": zone_metrics,
            }
            temporary_state = self._map_live_state_path.with_suffix(".tmp")
            temporary_state.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            temporary_state.replace(self._map_live_state_path)
        except (OSError, TypeError, ValueError, IndexError, AttributeError):
            LOGGER = getattr(backend, "LOGGER", None)
            if LOGGER:
                LOGGER.exception("Publication des données de carte impossible")

    @staticmethod
    def _world_pixel(lat, lon, zoom):
        lat = max(-85.05112878, min(85.05112878, lat))
        scale = 256 * (2 ** zoom)
        x = (lon + 180.0) / 360.0 * scale
        sin_lat = math.sin(math.radians(lat))
        y = (0.5 - math.log((1 + sin_lat) / (1 - sin_lat)) / (4 * math.pi)) * scale
        return x, y

    @staticmethod
    def _pixel_geo(x, y, zoom):
        scale = 256 * (2 ** zoom)
        lon = x / scale * 360.0 - 180.0
        n = math.pi - 2.0 * math.pi * y / scale
        lat = math.degrees(math.atan(math.sinh(n)))
        return lat, lon

    def _draw_map(self):
        canvas = getattr(self, "map_canvas", None)
        if canvas is None or not canvas.winfo_exists():
            return
        width, height = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
        canvas.delete("all")
        self._map_images = []
        center_x, center_y = self._world_pixel(self.map_center_lat, self.map_center_lon, self.map_zoom)
        left, top = center_x - width / 2, center_y - height / 2
        tile_min_x, tile_max_x = int(left // 256), int((left + width) // 256)
        tile_min_y, tile_max_y = int(top // 256), int((top + height) // 256)
        max_tile = 2 ** self.map_zoom
        for tx in range(tile_min_x, tile_max_x + 1):
            for ty in range(tile_min_y, tile_max_y + 1):
                if not 0 <= ty < max_tile:
                    continue
                normalized_x = tx % max_tile
                key = (self.map_zoom, normalized_x, ty)
                px, py = tx * 256 - left, ty * 256 - top
                tile = self._map_tiles.get(key)
                if tile is not None:
                    canvas.create_image(px, py, image=tile, anchor="nw")
                else:
                    canvas.create_rectangle(px, py, px + 256, py + 256, fill="#202a24", outline="#303d35")
                    if key not in getattr(self, "_map_pending", set()) and time.time() - self._map_errors.get(key, 0) > 300:
                        if not hasattr(self, "_map_pending"):
                            self._map_pending = set()
                        self._map_pending.add(key)
                        threading.Thread(target=self._fetch_map_tile, args=(key,), daemon=True).start()
        try:
            marker_world_x, marker_world_y = self._world_pixel(float(self.map_lat_var.get()), float(self.map_lon_var.get()), self.map_zoom)
        except (ValueError, TypeError):
            marker_world_x, marker_world_y = center_x, center_y
        marker_x, marker_y = marker_world_x - left, marker_world_y - top
        canvas.create_oval(marker_x - 8, marker_y - 8, marker_x + 8, marker_y + 8,
                           fill=self._accent_hex(), outline="white", width=2)
        canvas.create_text(marker_x + 10, marker_y - 12, text="Caméra", anchor="sw", fill="white",
                           font=(FONT, 9, "bold"))

    def _fetch_map_tile(self, key):
        z, x, y = key
        try:
            cache_dir = self.config_path.parent / "map-cache" / str(z)
            cache_file = cache_dir / f"{x}_{y}.png"
            cache_dir.mkdir(parents=True, exist_ok=True)
            if cache_file.is_file() and time.time() - cache_file.stat().st_mtime < 7 * 86400:
                raw = cache_file.read_bytes()
            else:
                request = urllib.request.Request(
                    f"https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                    headers={"User-Agent": "TrafficAI-LocalCamera/1.0 (camera-location-picker)"},
                )
                with urllib.request.urlopen(request, timeout=8) as response:
                    raw = response.read()
                cache_file.write_bytes(raw)
            self._map_queue.put((key, raw, None))
        except (OSError, urllib.error.URLError, TimeoutError) as exc:
            self._map_queue.put((key, None, str(exc)))

    def _drain_map_queue(self):
        try:
            while True:
                key, raw, error = self._map_queue.get_nowait()
                getattr(self, "_map_pending", set()).discard(key)
                if raw:
                    from io import BytesIO
                    pil = Image.open(BytesIO(raw)).convert("RGB")
                    self._map_tiles[key] = ImageTk.PhotoImage(pil)
                elif error:
                    self._map_errors[key] = time.time()
                    self.status.set("Carte indisponible hors ligne; vous pouvez entrer les coordonnées manuellement.")
            if getattr(self, "map_canvas", None) and self.map_canvas.winfo_exists():
                self._draw_map()
        except queue.Empty:
            pass
        try:
            while True:
                cache_key, results, error = self._geocode_queue.get_nowait()
                self._show_geocode_results(cache_key, results, error)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(300, self._drain_map_queue)

    def _map_click(self, event):
        width, height = self.map_canvas.winfo_width(), self.map_canvas.winfo_height()
        center_x, center_y = self._world_pixel(self.map_center_lat, self.map_center_lon, self.map_zoom)
        lat, lon = self._pixel_geo(center_x + event.x - width / 2, center_y + event.y - height / 2, self.map_zoom)
        self.map_lat_var.set(f"{lat:.6f}")
        self.map_lon_var.set(f"{lon:.6f}")
        self._save_camera_location()

    def _map_drag_start(self, event):
        self._map_drag_origin = (event.x, event.y, self.map_center_lat, self.map_center_lon)

    def _map_drag(self, event):
        if not self._map_drag_origin:
            return
        sx, sy, lat, lon = self._map_drag_origin
        cx, cy = self._world_pixel(lat, lon, self.map_zoom)
        self.map_center_lat, self.map_center_lon = self._pixel_geo(cx - (event.x - sx), cy - (event.y - sy), self.map_zoom)
        self._draw_map()

    def _map_wheel(self, event):
        self._change_map_zoom(1 if event.delta > 0 else -1)

    def _change_map_zoom(self, delta):
        self.map_zoom = max(3, min(19, self.map_zoom + delta))
        self._draw_map()

    def _map_reset_kinshasa(self):
        self.map_center_lat, self.map_center_lon = -4.325, 15.322
        self.map_zoom = 12
        self.map_lat_var.set(f"{self.map_center_lat:.6f}")
        self.map_lon_var.set(f"{self.map_center_lon:.6f}")
        self._save_camera_location()

    def _save_camera_location(self):
        try:
            lat = float(self.map_lat_var.get().replace(",", "."))
            lon = float(self.map_lon_var.get().replace(",", "."))
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError
        except ValueError:
            self.status.set("Coordonnées invalides : latitude −90…90, longitude −180…180.")
            return
        self.map_center_lat, self.map_center_lon = lat, lon
        place = self.camera_location_var.get().strip()
        if " · GPS " in place:
            place = place.split(" · GPS ", 1)[0]
        elif place.startswith("GPS "):
            place = ""
        try:
            self.map_location_path.parent.mkdir(parents=True, exist_ok=True)
            self.map_location_path.write_text(json.dumps({"latitude": lat, "longitude": lon, "place": place}, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            self.status.set(f"Impossible d’enregistrer la position : {exc}")
            return
        self.camera_location_var.set(self._telegram_location(place, lat, lon))
        self.save_control_config()
        self._draw_map()
        self.status.set(f"Position caméra enregistrée : {lat:.6f}, {lon:.6f} · prête pour les alertes Telegram.")

    # ── Recorded video browser/download ───────────────────────────────
    def _build_recordings_tab(self, tab):
        frame = ctk.CTkFrame(tab, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=4, pady=5)
        self._label(frame, "Vidéos enregistrées", 14, "bold").pack(anchor="w", pady=(8, 3))
        self._label(frame, "Les fichiers sont aussi dans le dossier Téléchargements\\TricolorAI du PC.",
                    10, color=SUBTEXT, wraplength=305, justify="left").pack(anchor="w", pady=(0, 8))
        self.recordings_list = ctk.CTkScrollableFrame(frame, fg_color=PANEL_ALT, corner_radius=8)
        self.recordings_list.pack(fill="both", expand=True, pady=(0, 8))
        self.recording_link_var = ctk.StringVar(value="http://localhost:6082/")
        actions = ctk.CTkFrame(frame, fg_color="transparent")
        actions.pack(fill="x", pady=(0, 5))
        actions.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(actions, text="Copier lien de lecture", command=self._copy_recording_play_link,
            fg_color=PANEL, hover_color=ACCENT_HOVER, text_color=TEXT,
            height=35, corner_radius=6, font=(FONT, 10, "bold")).grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.recording_download_button = ctk.CTkButton(actions, text="Télécharger la vidéo",
            command=self._copy_recording_download_link, fg_color=ACCENT, hover_color=ACCENT_HOVER,
            text_color="#101411", height=35, corner_radius=6, font=(FONT, 10, "bold"))
        self.recording_download_button.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        ctk.CTkEntry(frame, textvariable=self.recording_link_var, height=30, corner_radius=7).pack(fill="x")
        self._label(frame, "Copiez le lien puis ouvrez-le dans Opera : lecture avec barre de recherche ou téléchargement direct.",
                    9, color=SUBTEXT, wraplength=305, justify="left").pack(anchor="w", pady=(5, 5))
        self._recording_choice = ctk.StringVar(value="")

    def _recordings_directory(self):
        return Path(os.environ.get("TRICOLOR_EXPORT_DIR", "/exports"))

    def _refresh_recordings(self):
        if not getattr(self, "recordings_list", None) or not self.recordings_list.winfo_exists():
            return
        for child in self.recordings_list.winfo_children():
            child.destroy()
        files = sorted((path for path in self._recordings_directory().glob("*.mp4") if path.is_file() and path.stat().st_size > 1024),
                       key=lambda path: path.stat().st_mtime, reverse=True)
        if not files:
            self._label(self.recordings_list, "Aucun enregistrement MP4 trouvé.", 10, color=SUBTEXT,
                        wraplength=280, justify="left").pack(anchor="w", padx=8, pady=8)
            return
        for path in files[:100]:
            size = path.stat().st_size / (1024 * 1024)
            modified = time.strftime("%d/%m %H:%M", time.localtime(path.stat().st_mtime))
            radio = ctk.CTkRadioButton(self.recordings_list,
                text=f"{path.name}\n{size:.1f} Mo · {modified}", variable=self._recording_choice,
                value=path.name, command=lambda selected=path.name: self._set_recording_link(selected),
                fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=TEXT,
                font=(FONT, 10), width=300)
            radio.pack(anchor="w", fill="x", padx=6, pady=5)
        if self._recording_choice.get() not in {path.name for path in files}:
            self._recording_choice.set(files[0].name)
        self._set_recording_link(self._recording_choice.get())

    def _set_recording_link(self, filename):
        if filename:
            self.recording_link_var.set(f"http://localhost:6082/download/{quote(filename)}")

    def _copy_recording_play_link(self):
        filename = self._recording_choice.get()
        path = self._recordings_directory() / filename
        if not filename or not path.is_file():
            self.status.set("Sélectionnez un enregistrement disponible.")
            return
        link = f"http://localhost:6082/{quote(filename)}"
        self.clipboard_clear()
        self.clipboard_append(link)
        self.recording_link_var.set(link)
        self.status.set("Lien de lecture copié. Collez-le dans Opera pour lire et parcourir la vidéo.")

    def _copy_recording_download_link(self):
        filename = self._recording_choice.get()
        path = self._recordings_directory() / filename
        if not filename or not path.is_file():
            self.status.set("Sélectionnez un enregistrement disponible.")
            return
        link = f"http://localhost:6082/download/{quote(filename)}"
        self.recording_link_var.set(link)
        self.clipboard_clear()
        self.clipboard_append(link)
        self.status.set("Lien de téléchargement copié. Collez-le dans Opera pour enregistrer le MP4 sur le PC.")

    def _schedule_recording_refresh(self):
        self._refresh_recordings()
        if self.winfo_exists():
            self._video_refresh_job = self.after(5000, self._schedule_recording_refresh)

    # ── Zone selection/editing ────────────────────────────────────────
    def _refresh_zone_selector(self):
        if not getattr(self, "edit_zone_menu", None):
            return
        choices = {}
        for name in self.custom_zones:
            named = name in self.named_zone_names
            forbidden = name in self.forbidden_zone_names
            label = "Zone nommée + interdite" if named and forbidden else "Zone nommée" if named else "Zone interdite" if forbidden else "Zone sans fonction"
            choices[f"{label} · {name}"] = ("zone", name)
        for direction in DIRECTIONS:
            for role, label in (("in", "entrée"), ("out", "sortie")):
                if self.zones[direction][role]:
                    choices[f"Zone voie {direction} · {label}"] = ("standard", (direction, role))
        for name in self.count_lines:
            choices[f"Ligne · {name}"] = ("line", name)
        self._trace_choice_map = choices
        values = list(choices) or ["Aucun élément"]
        self.edit_zone_menu.configure(values=values)
        current = None
        if self._selected_line_original:
            current = f"Ligne · {self._selected_line_original}"
        elif self._selected_zone_original:
            current = next((label for label, item in choices.items()
                            if item == ("zone", self._selected_zone_original)), None)
        elif self._selected_standard_zone:
            direction, role = self._selected_standard_zone
            current = f"Zone voie {direction} · {'entrée' if role == 'in' else 'sortie'}"
        self.edit_zone_menu.set(current if current in choices else values[0])

    def next_line_name(self):
        used = {str(name).strip().casefold() for name in self.count_lines}
        index = 1
        while f"l{index}".casefold() in used:
            index += 1
        return f"L{index}"

    def next_zone_name(self):
        used = {str(name).strip().casefold() for name in set(self.custom_zones) | set(self.count_lines)}
        index = 1
        while f"z{index}" in used:
            index += 1
        return f"Z{index}"

    def next_forbidden_zone_name(self):
        used = {str(name).strip().casefold() for name in set(self.custom_zones) | set(self.count_lines)}
        index = 1
        while f"zt{index}" in used:
            index += 1
        return f"ZT{index}"

    def _toggle_named_zone_feature(self):
        if self.named_zone_enabled.get():
            self.line_wrong_way_enabled.set(False)
            if self._selected_line_original or self._selected_standard_zone:
                self._selected_line_original = None
                self._selected_standard_zone = None
                self._selected_trace_active = False
                self.draft = []
            if self.drawing_line.get():
                self.drawing_line.set(False)
            self.custom_zone_mode.set(True)
            if not self._selected_zone_original and (
                not self.draft or self.custom_zone_name.get().strip().upper().startswith("ZT")
            ):
                self.custom_zone_name.set(self.next_zone_name())
            self.zone_class_title.set("Classes ZN · suivies")
            self.status.set("Zone nommée : le suivi du temps d’arrêt est activé pour ce polygone.")
        else:
            self.status.set("Fonction Zone nommée désactivée pour le prochain polygone.")
        self.draw()

    def _toggle_forbidden_zone_mode(self):
        if self.forbidden_zone_mode.get():
            self.line_wrong_way_enabled.set(False)
            if self._selected_line_original or self._selected_standard_zone:
                self._selected_line_original = None
                self._selected_standard_zone = None
                self._selected_trace_active = False
                self.draft = []
            if self.drawing_line.get():
                self.drawing_line.set(False)
            self.custom_zone_mode.set(True)
            if not self._selected_zone_original and not self.named_zone_enabled.get() and (
                not self.draft or not self.custom_zone_name.get().strip().upper().startswith("ZT")
            ):
                self.custom_zone_name.set(self.next_forbidden_zone_name())
            self.forbidden_class_title.set("Classes ZT · interdites")
            self.status.set("Zone interdite : cochez les classes proscrites. Les classes décochées sont autorisées.")
        else:
            self.status.set("Fonction Zone interdite désactivée pour le prochain polygone.")
        self.draw()

    def _toggle_line_wrong_way_setting(self):
        if self._selected_line_original:
            self.status.set("Option de ligne modifiée. Cliquez Terminer pour l’enregistrer.")
        elif self.line_wrong_way_enabled.get():
            self.status.set("La prochaine ligne tracée signalera les passages opposés au sens normal choisi.")
        else:
            self.status.set("La prochaine ligne comptera IN/OUT sans alerte de sens inverse.")

    def _speed_status_text(self):
        if self.speed_transform is None:
            return "Calibrage absent : mesurez une surface routière avec 4 clics pour calculer des km/h."
        return "Calibrage chargé : les km/h seront ajoutés aux labels des véhicules (pas des personnes)."

    def _speed_source_key(self):
        if self.frame is None or self.source is None:
            return None
        height, width = self.frame.shape[:2]
        source_id = str(self.source)
        digest = hashlib.sha256(source_id.encode("utf-8", errors="replace")).hexdigest()[:20]
        return f"{digest}_{width}x{height}"

    def _persist_speed_calibration(self):
        key = self._speed_source_key()
        if not key or self.speed_transform is None or len(self.speed_calibration.get("source_points", [])) != 4:
            return
        try:
            self.speed_calibrations_path.parent.mkdir(parents=True, exist_ok=True)
            saved = json.loads(self.speed_calibrations_path.read_text(encoding="utf-8")) if self.speed_calibrations_path.exists() else {}
            if not isinstance(saved, dict):
                saved = {}
            saved[key] = self.speed_calibration
            temporary_path = self.speed_calibrations_path.with_suffix(".tmp")
            temporary_path.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary_path.replace(self.speed_calibrations_path)
        except (OSError, TypeError, ValueError):
            self.status.set("Calibrage actif, mais sa sauvegarde persistante a échoué. Consultez les logs.")

    def _restore_speed_calibration(self):
        key = self._speed_source_key()
        if not key or not self.speed_calibrations_path.is_file():
            return False
        try:
            saved = json.loads(self.speed_calibrations_path.read_text(encoding="utf-8"))
            calibration = saved.get(key) if isinstance(saved, dict) else None
            points = np.asarray((calibration or {}).get("source_points", []), dtype=np.float32)
            width_m = float((calibration or {}).get("width_m", 0))
            length_m = float((calibration or {}).get("length_m", 0))
            if points.shape != (4, 2) or not np.isfinite(points).all() or width_m <= 0 or length_m <= 0:
                return False
            targets = np.asarray([[0, 0], [width_m, 0], [width_m, length_m], [0, length_m]], dtype=np.float32)
            transform = cv2.getPerspectiveTransform(points, targets)
            if not np.isfinite(transform).all():
                return False
            self.speed_calibration = calibration
            self.speed_transform = transform
            self.speed_width_var.set(str(width_m))
            self.speed_length_var.set(str(length_m))
            return True
        except (OSError, TypeError, ValueError, cv2.error):
            return False

    def load_video(self, filename, zones_path=None):
        # Évite de réutiliser par erreur la calibration de la vidéo précédente.
        self.speed_calibration = {}
        self.speed_transform = None
        super().load_video(filename, zones_path)
        if self.cap is None or self.frame is None or str(self.source) != str(filename):
            self._refresh_speed_status()
            return
        # Un calibrage enregistré dans le profil de zones reste prioritaire.
        if self.speed_transform is not None:
            self._persist_speed_calibration()
        else:
            self._restore_speed_calibration()
        self._refresh_speed_status()

    def _refresh_speed_status(self):
        if hasattr(self, "speed_status_var"):
            self.speed_status_var.set(self._speed_status_text())

    def _toggle_speed_labels(self):
        if not self.show_speed_labels.get():
            self.status.set("Affichage des vitesses masqué.")
        else:
            # Le label de vitesse complète le nom de classe : il ne doit pas
            # rester invisible parce que l'option indépendante des labels a été coupée.
            self.show_detection_labels.set(True)
            if self.speed_transform is None:
                self.status.set("Vitesse activée, mais aucun calibrage n’est chargé. Faites les 4 clics sur une surface mesurée.")
            elif self.cap is None:
                self.status.set("Calibrage prêt. Chargez une vidéo puis démarrez l’inférence.")
            elif self.running:
                self.status.set("Vitesse activée : les labels km/h apparaissent après le suivi des véhicules (environ 0,5 s).")
            else:
                position = self.cap.get(cv2.CAP_PROP_POS_FRAMES)
                total = self.cap.get(cv2.CAP_PROP_FRAME_COUNT)
                if self.model is not None and total > 0 and position >= total - 1:
                    self.start()
                    if self.running:
                        self.status.set("Vidéo relancée : calcul des vitesses en km/h sur les véhicules.")
                else:
                    self.status.set("Vitesse activée : cliquez sur Démarrer pour afficher les km/h sur les prochains frames.")
        self._refresh_speed_status()

    def start_speed_calibration(self):
        super().start_speed_calibration()
        self._refresh_speed_status()

    def _finish_speed_calibration(self):
        super()._finish_speed_calibration()
        self._persist_speed_calibration()
        self._refresh_speed_status()

    def _select_zone_to_edit(self, selection):
        item = getattr(self, "_trace_choice_map", {}).get(selection)
        if not item:
            return
        kind, key = item
        self._selected_zone_original = None
        self._selected_line_original = None
        self._selected_standard_zone = None
        self.draft = []
        if kind == "zone":
            self._selected_zone_original = key
            self.custom_zone_name.set(key)
            self.custom_zone_mode.set(True)
            self.drawing_line.set(False)
            self.named_zone_enabled.set(key in self.named_zone_names)
            self.forbidden_zone_mode.set(key in self.forbidden_zone_names)
            self.line_wrong_way_enabled.set(False)
            self.zone_class_title.set("Classes ZN · suivies")
            classes = self.custom_zone_class_filters.get(key, set())
            self.custom_zone_classes.set(",".join(sorted(classes)))
            for class_name, variable in self.zone_class_buttons.items():
                variable.set(class_name in classes)
            forbidden_classes = self.forbidden_zone_classes.get(key, set())
            for class_name, variable in self.forbidden_class_buttons.items():
                variable.set(class_name in forbidden_classes)
            self.stationary_threshold_var.set(str(self.stationary_thresholds.get(key, 6)))
            self.zone_vehicle_threshold_var.set(str(self.zone_vehicle_thresholds.get(key, self.safe_control_values().max_vehicles)))
            self.forbidden_threshold_var.set(str(self.forbidden_thresholds.get(key, 6)))
            self.status.set(f"Zone « {key} » sélectionnée. Choisissez ses fonctions et classes, puis cliquez Terminer. Redessinez seulement si vous voulez changer sa forme.")
        elif kind == "line":
            self._selected_line_original = key
            self.custom_zone_name.set(key)
            self.role.set(self.count_line_directions.get(key, "in"))
            self.line_wrong_way_enabled.set(key in self.wrong_way_lines)
            self.custom_zone_mode.set(False)
            self.named_zone_enabled.set(False)
            self.forbidden_zone_mode.set(False)
            self.drawing_line.set(True)
            self.status.set(f"Ligne {key} sélectionnée. IN/OUT compte les passages ; l’alerte de sens inverse est optionnelle. Cliquez Terminer pour appliquer le sens et l’option, ou retracez la ligne pour la déplacer.")
        else:
            direction, role = key
            self._selected_standard_zone = key
            self.direction.set(direction)
            self.role.set(role)
            self.custom_zone_name.set(f"Zone {direction} {'entrée' if role == 'in' else 'sortie'}")
            self.custom_zone_mode.set(False)
            self.drawing_line.set(False)
            self.forbidden_zone_mode.set(False)
            self.named_zone_enabled.set(False)
            self.line_wrong_way_enabled.set(False)
            self.zone_class_title.set("Classes ZN · suivies")
            self.status.set(f"Zone de voie {direction} ({'entrée' if role == 'in' else 'sortie'}) sélectionnée. Redessinez puis cliquez Terminer.")
        self._selected_trace_active = True
        self.draw()

    def _remove_selected_zone(self):
        selection = self.edit_zone_menu.get()
        kind, key = getattr(self, "_trace_choice_map", {}).get(selection, (None, None))
        if kind is None or not self._selected_trace_active:
            self.status.set("Sélectionnez une zone ou une ligne à effacer.")
            return
        if kind == "zone":
            for collection in (self.custom_zones, self.custom_zone_class_filters, self.custom_zone_metrics,
                               self.forbidden_zone_classes, self.stationary_thresholds, self.zone_vehicle_thresholds,
                               self.forbidden_thresholds, self.custom_zone_detectors):
                collection.pop(key, None)
            self.named_zone_names.discard(key)
            self.forbidden_zone_names.discard(key)
        elif kind == "line":
            self.count_lines.pop(key, None)
            self.count_line_classes.pop(key, None)
            self.count_line_directions.pop(key, None)
            self.wrong_way_lines.discard(key)
            self.line_counters.pop(key, None)
            card = self.line_cards.pop(key, None)
            if card:
                card[0].destroy()
        else:
            direction, role = key
            self.zones[direction][role] = []
            self.zone_detectors[direction][role] = None
        if not self.custom_zones and not self.count_lines and not any(
            self.zones[d][r] for d in DIRECTIONS for r in ("in", "out")
        ):
            self.zones_enabled = False
            self.zone_choice.set(NO_ZONES)
        self._selected_zone_original = None
        self._selected_line_original = None
        self._selected_standard_zone = None
        self._selected_trace_active = False
        self.custom_zone_mode.set(False)
        self.named_zone_enabled.set(False)
        self.drawing_line.set(False)
        self.forbidden_zone_mode.set(False)
        self.zone_class_title.set("Classes ZN · suivies")
        self.draft = []
        self.reset()
        self._refresh_zone_selector()
        self.draw()
        self.status.set(f"{('Zone' if kind != 'line' else 'Ligne')} « {key if kind != 'standard' else selection} » effacée de la configuration active. Sauvegardez pour mettre à jour le fichier profil.")

    def _rename_selected_trace(self):
        selection = self.edit_zone_menu.get()
        kind, old_name = getattr(self, "_trace_choice_map", {}).get(selection, (None, None))
        if not self._selected_trace_active or kind not in {"zone", "line"}:
            self.status.set("Sélectionnez une zone ou une ligne avant de la renommer.")
            return
        new_name = self.custom_zone_name.get().strip()
        if not new_name:
            self.status.set("Le nouveau nom ne peut pas être vide.")
            return
        existing = (set(self.custom_zones) | set(self.count_lines)) - {old_name}
        if new_name in existing:
            self.status.set(f"Le nom « {new_name} » est déjà utilisé.")
            return
        if new_name == old_name:
            self.status.set("Le nom n’a pas changé.")
            return
        if kind == "zone":
            self.custom_zones[new_name] = self.custom_zones.pop(old_name)
            for collection in (self.custom_zone_class_filters, self.custom_zone_metrics,
                               self.forbidden_zone_classes, self.stationary_thresholds, self.zone_vehicle_thresholds,
                               self.forbidden_thresholds, self.custom_zone_detectors):
                if old_name in collection:
                    collection[new_name] = collection.pop(old_name)
            if old_name in self.forbidden_zone_names:
                self.forbidden_zone_names.discard(old_name)
                self.forbidden_zone_names.add(new_name)
            if old_name in self.named_zone_names:
                self.named_zone_names.discard(old_name)
                self.named_zone_names.add(new_name)
            self._selected_zone_original = new_name
        else:
            self.count_lines[new_name] = self.count_lines.pop(old_name)
            if old_name in self.count_line_classes:
                self.count_line_classes[new_name] = self.count_line_classes.pop(old_name)
            self.count_line_directions[new_name] = self.count_line_directions.pop(old_name, "in")
            if old_name in self.wrong_way_lines:
                self.wrong_way_lines.discard(old_name)
                self.wrong_way_lines.add(new_name)
            if old_name in self.line_counters:
                self.line_counters[new_name] = self.line_counters.pop(old_name)
            card = self.line_cards.pop(old_name, None)
            if card:
                card[0].destroy()
            self._selected_line_original = new_name
        self.custom_zone_name.set(new_name)
        self._refresh_zone_selector()
        self.reset()
        self.draw()
        self.status.set(f"Élément renommé « {old_name} » → « {new_name} ». Sauvegardez pour mettre à jour le profil.")

    def _clear_all_zones(self):
        self.pause()
        self._last_loaded_profile = None
        self.zones = {direction: {"in": [], "out": []} for direction in DIRECTIONS}
        self.custom_zones.clear()
        self.named_zone_names.clear()
        self.custom_zone_class_filters.clear()
        self.custom_zone_metrics.clear()
        self.stationary_thresholds.clear()
        self.zone_vehicle_thresholds.clear()
        self.forbidden_thresholds.clear()
        self.custom_zone_detectors.clear()
        self.forbidden_zone_classes.clear()
        self.forbidden_zone_names.clear()
        self.forbidden_zone_alerts.clear()
        self.forbidden_zone_mode.set(False)
        if hasattr(self, "zone_class_title"):
            self.zone_class_title.set("Classes ZN · suivies")
            self.named_zone_enabled.set(False)
        self.count_lines.clear()
        self.count_line_classes.clear()
        self.count_line_directions.clear()
        self.wrong_way_lines.clear()
        self.illegal_movements.clear()
        self.movement_crossings.clear()
        self.line_wrong_way_enabled.set(False)
        self.line_counters.clear()
        self.line_cards.clear()
        self.zone_detectors = {direction: {"in": None, "out": None} for direction in DIRECTIONS}
        self.zones_enabled = False
        self.zone_choice.set(NO_ZONES)
        self.custom_zone_mode.set(False)
        self.named_zone_enabled.set(False)
        self.drawing_line.set(False)
        self._selected_zone_original = None
        self._selected_line_original = None
        self._selected_standard_zone = None
        self._selected_trace_active = False
        self.draft = []
        self.reset()
        self._refresh_zone_selector()
        self.draw()
        self.status.set("Profil vidé : le traitement est maintenant en mode Sans zones.")

    def clear(self):
        if self._selected_trace_active and self.edit_zone_menu.get() in getattr(self, "_trace_choice_map", {}):
            self._remove_selected_zone()
        elif self.draft:
            self.draft = []
            self.draw()
            self.status.set("Les points du tracé en cours ont été effacés.")
        elif self.drawing_line.get():
            self.status.set("Aucun nouveau point de ligne à effacer. Sélectionnez une ligne existante pour la retirer.")
        else:
            super().clear()
            self._refresh_zone_selector()

    def finish(self):
        old_name = self._selected_zone_original
        new_name = self.custom_zone_name.get().strip()
        selected_line = self._selected_line_original
        if selected_line and not self.draft and selected_line in self.count_lines:
            self.count_line_directions[selected_line] = self.role.get()
            if self.line_wrong_way_enabled.get():
                self.wrong_way_lines.add(selected_line)
            else:
                self.wrong_way_lines.discard(selected_line)
            expected = self.role.get().upper()
            alert_mode = "alerte de sens inverse active" if self.line_wrong_way_enabled.get() else "comptage IN/OUT uniquement"
            self.drawing_line.set(False)
            self._selected_line_original = None
            self._selected_trace_active = False
            self._refresh_zone_selector()
            self.line_wrong_way_enabled.set(False)
            self.draw()
            self.status.set(f"Ligne {selected_line} mise à jour · sens normal {expected} · {alert_mode}.")
            return
        if self.custom_zone_mode.get() and old_name and not self.draft and old_name in self.custom_zones:
            # Terminer peut aussi appliquer/modifier les fonctions de la zone
            # sans obliger l’utilisateur à retracer son polygone.
            self.draft = [list(point) for point in self.custom_zones[old_name]]
        if self.custom_zone_mode.get() and len(self.draft) >= 3:
            # Validate before delegating: the legacy backend removes a zone on
            # an invalid threshold, which would otherwise discard the selected
            # saved polygon while the user is only trying to redraw it.
            try:
                if self.named_zone_enabled.get():
                    stop_threshold = float(self.stationary_threshold_var.get().replace(",", "."))
                    vehicle_threshold = int(self.zone_vehicle_threshold_var.get())
                    if not np.isfinite(stop_threshold) or stop_threshold <= 0 or vehicle_threshold < 1:
                        raise ValueError
                if self.forbidden_zone_mode.get():
                    forbidden_threshold = float(self.forbidden_threshold_var.get().replace(",", "."))
                    if not np.isfinite(forbidden_threshold) or forbidden_threshold <= 0:
                        raise ValueError
            except (TypeError, ValueError):
                self.status.set("Vérifiez les seuils : immobilité, capacité ZN et présence interdite doivent être positifs.")
                return
            if not self.named_zone_enabled.get() and not self.forbidden_zone_mode.get():
                self.status.set("Sélectionnez Zone nommée, Zone interdite, ou les deux avant de terminer.")
                return
            if self.forbidden_zone_mode.get() and not any(
                variable.get() for variable in self.forbidden_class_buttons.values()
            ):
                self.status.set("Zone interdite : cochez au moins une classe interdite. Les classes décochées resteront autorisées.")
                return
            if not new_name:
                self.status.set("Donnez un nom à la zone avant de la valider.")
                return
            if new_name in self.custom_zones and new_name != old_name:
                self.status.set(f"Le nom « {new_name} » est déjà utilisé. Choisissez un nom libre.")
                return
            super().finish()
            if new_name in self.custom_zones and old_name and old_name != new_name:
                for collection in (self.custom_zones, self.custom_zone_class_filters, self.custom_zone_metrics,
                                   self.forbidden_zone_classes, self.stationary_thresholds, self.zone_vehicle_thresholds,
                                   self.forbidden_thresholds, self.custom_zone_detectors):
                    collection.pop(old_name, None)
                self.forbidden_zone_names.discard(old_name)
                if old_name in self.named_zone_names:
                    self.named_zone_names.discard(old_name)
                    self.named_zone_names.add(new_name)
            self._selected_zone_original = None
            self._selected_trace_active = False
            self._refresh_zone_selector()
        else:
            super().finish()
            self._selected_standard_zone = None
            self._selected_trace_active = False
            self._refresh_zone_selector()

    def load_zones(self, path):
        super().load_zones(path)
        if self.speed_transform is None:
            self._restore_speed_calibration()
        else:
            self._persist_speed_calibration()
        self._refresh_speed_status()
        self._last_loaded_profile = Path(path).name
        self._selected_zone_original = None
        self._selected_line_original = None
        self._selected_standard_zone = None
        self._selected_trace_active = False
        self._refresh_zone_selector()

    def toggle_custom_zone_mode(self):
        if self.custom_zone_mode.get() and self._selected_line_original:
            self._selected_line_original = None
            self._selected_trace_active = False
            self.draft = []
        if self.custom_zone_mode.get() and self._selected_standard_zone:
            self._selected_standard_zone = None
            self._selected_trace_active = False
            self.draft = []
        super().toggle_custom_zone_mode()

    def save(self):
        selected = self.zone_choice.get()
        self._preferred_zone_save_name = selected if selected.lower().endswith(".json") else self._last_loaded_profile
        try:
            super().save()
        finally:
            self._preferred_zone_save_name = None

    def load_selected_zones(self):
        if self.zone_choice.get() == NO_ZONES:
            self._last_loaded_profile = None
            self._clear_all_zones()
            self._refresh_speed_status()
            return
        super().load_selected_zones()
        self._refresh_speed_status()
        self._selected_zone_original = None
        self._refresh_zone_selector()

    # ── Modern-only per-class annotation palettes and global theme ────
    def _accent_hex(self):
        return {"vert": backend.TRAFFIC_GREEN, "rouge": "#ff1f2d", "violet": "#bd4dff", "jaune": "#ffd400", "bleu": "#168cff"}.get(self.annotation_palette.get(), backend.TRAFFIC_GREEN)

    def _accent_hover_hex(self):
        return {"vert": "#2cb800", "rouge": "#d10f20", "violet": "#8f2bdb", "jaune": "#d4ae00", "bleu": "#0869d6"}.get(self.annotation_palette.get(), "#2cb800")

    def apply_annotation_colors(self):
        car_color = self._accent_hex()
        colors = {"car": car_color, "truck": "#facc15", "motorcycle": "#f97316",
                  "motorbike": "#f97316", "bike": "#f97316", "person": "#3b82f6", "bus": "#a855f7"}
        ratio = self.marker_size_percent / 100
        thickness = max(1, round(4 * ratio))
        radius = max(1, round(8 * ratio))
        outline = max(1, round(2 * ratio))
        triangle = max(1, round(22 * ratio))
        corner = max(1, round(30 * ratio))
        self.class_icons = backend.TrafficIconAnnotator(size=max(1, round(32 * ratio)))
        self.origin_annotators = {}
        for direction, value in COLORS.items():
            color = sv.Color.from_hex(value)
            self.origin_annotators[direction] = {
                "Triangles": sv.TriangleAnnotator(color=color, base=triangle, height=triangle, outline_thickness=outline),
                "Points": sv.DotAnnotator(color=color, radius=radius, outline_thickness=outline),
                "Boîtes": sv.BoxAnnotator(color=color, thickness=thickness),
                "Boîtes arrondies": sv.RoundBoxAnnotator(color=color, thickness=thickness),
                "Ellipses": sv.EllipseAnnotator(color=color, thickness=thickness),
                "Actuelle": sv.BoxCornerAnnotator(color=color, thickness=thickness, corner_length=corner),
            }
        self.class_annotation_colors = colors
        names = tuple(colors)
        self.box_annotators = {
            mode: {name: (sv.DotAnnotator(color=sv.Color.from_hex(color), radius=radius, outline_thickness=outline)
                          if mode == "Points" else factory(color=sv.Color.from_hex(color), thickness=thickness))
                   for name, color in colors.items()}
            for mode, factory in (("Boîtes", sv.BoxAnnotator), ("Boîtes arrondies", sv.RoundBoxAnnotator), ("Ellipses", sv.EllipseAnnotator),
                                  ("Points", sv.DotAnnotator))
        }
        self.no_zone_class_box_annotators = {
            mode: {name: (sv.DotAnnotator(color=sv.Color.from_hex(color), radius=radius, outline_thickness=outline)
                          if mode == "Points" else factory(color=sv.Color.from_hex(color), thickness=thickness))
                   for name, color in colors.items()}
            for mode, factory in (("Boîtes", sv.BoxAnnotator), ("Boîtes arrondies", sv.RoundBoxAnnotator), ("Ellipses", sv.EllipseAnnotator),
                                  ("Points", sv.DotAnnotator))
        }
        self.no_zone_box_annotators = {
            mode: factory(color=sv.Color.from_hex(car_color), thickness=thickness) if mode != "Points"
            else sv.DotAnnotator(color=sv.Color.from_hex(car_color), radius=radius, outline_thickness=outline)
            for mode, factory in (("Boîtes", sv.BoxAnnotator), ("Boîtes arrondies", sv.RoundBoxAnnotator), ("Ellipses", sv.EllipseAnnotator),
                                  ("Points", sv.DotAnnotator))
        }
        self.no_zone_label_annotator = sv.LabelAnnotator(color=sv.Color.from_hex(car_color), text_color=sv.Color.WHITE,
            text_scale=0.68, text_thickness=2, text_padding=5, text_position=sv.Position.CENTER)
        self.label_annotators = {name: sv.LabelAnnotator(color=sv.Color.from_hex(color), text_color=sv.Color.WHITE,
            text_scale=0.68, text_thickness=2, text_padding=5, text_position=sv.Position.CENTER)
            for name, color in colors.items()}
        self.triangle_class_annotators = {
            "person": sv.TriangleAnnotator(color=sv.Color.from_hex(colors["person"]), base=triangle, height=triangle, outline_thickness=outline),
            "motorcycle": sv.TriangleAnnotator(color=sv.Color.from_hex(colors["motorcycle"]), base=triangle, height=triangle, outline_thickness=outline),
            "vehicle": sv.TriangleAnnotator(color=sv.Color.from_hex(car_color), base=triangle, height=triangle, outline_thickness=outline),
        }
        self.triangle_annotator = sv.TriangleAnnotator(color=sv.Color.from_hex(car_color), base=triangle, height=triangle, outline_thickness=outline)
        self.unknown_corner_annotator = sv.BoxCornerAnnotator(color=sv.Color.from_hex(car_color), thickness=thickness, corner_length=corner)
        self.trace_annotator = sv.TraceAnnotator(color=sv.Color.from_hex(car_color), position=sv.Position.CENTER,
            trace_length=50, thickness=3, color_lookup=sv.ColorLookup.CLASS)
        self.corner_annotators = {direction: sv.BoxCornerAnnotator(
            color=sv.Color.from_hex(car_color if self.annotation_red.get() else COLORS[direction]),
            thickness=thickness, corner_length=corner) for direction in DIRECTIONS}
        self.no_zone_class_corner_annotators = {
            name: sv.BoxCornerAnnotator(color=sv.Color.from_hex(color), thickness=thickness, corner_length=corner)
            for name, color in colors.items()
        }
        self.no_zone_class_triangle_annotators = {
            name: sv.TriangleAnnotator(color=sv.Color.from_hex(color), base=triangle, height=triangle, outline_thickness=outline)
            for name, color in colors.items()
        }
        self.base_class_annotation_colors = dict(colors)
        self._apply_ui_accent_theme()
        if hasattr(self, "annotation_color_button"):
            self.annotation_color_button.configure(fg_color=car_color,
                hover_color=self._accent_hover_hex(), text_color="white" if self.annotation_palette.get() != "vert" else "#06120a")
        self.draw()

    def _apply_ui_accent_theme(self):
        accent, hover = self._accent_hex(), self._accent_hover_hex()
        replacements = {
            "#72f000": accent, "#39e600": accent, "#ff1f2d": accent, "#bd4dff": accent,
            "#5ec900": hover, "#2cb800": hover, "#d10f20": hover, "#8f2bdb": hover,
            "#2cc985": accent,
        }

        def recolor(widget):
            for option in ("fg_color", "hover_color", "button_color", "button_hover_color", "selected_color",
                           "selected_hover_color", "progress_color", "border_color", "text_color"):
                try:
                    current = widget.cget(option)
                    if isinstance(current, str) and current.lower() in replacements:
                        widget.configure(**{option: replacements[current.lower()]})
                except Exception:
                    pass
            try:
                children = widget.winfo_children()
            except Exception:
                children = []
            for child in children:
                recolor(child)
        recolor(self)
        try:
            self.dashboard_tabs.configure(
                segmented_button_selected_color=accent,
                segmented_button_selected_hover_color=hover)
        except Exception:
            pass
        if getattr(self, "intersection_canvas", None):
            canvas = self.intersection_canvas
            self._paint_intersection(canvas, max(1, canvas.winfo_width()), max(1, canvas.winfo_height()))

    def dashboard(self):
        super().dashboard()
        if self.annotation_palette.get() == "vert":
            return
        red = self._accent_hex()
        for title in getattr(self, "card_titles", {}).values():
            try:
                title.configure(text_color=red)
            except Exception:
                pass
        for widget in (getattr(self, "crossed_label", None), getattr(self, "congestion_label", None)):
            if widget is not None:
                try:
                    widget.configure(text_color=red)
                except Exception:
                    pass
        for chart_name in ("activity_chart", "wait_chart", "traversal_chart", "performance_chart"):
            chart = getattr(self, chart_name, None)
            if chart is None:
                continue
            for item in chart.find_all():
                try:
                    fill = str(chart.itemcget(item, "fill")).lower()
                    if fill in {"#86efac", "#bbf7d0", "#16a34a", "#39e600"}:
                        chart.itemconfigure(item, fill=red)
                except Exception:
                    pass

    def toggle_annotation_color(self):
        choices = ["vert", "rouge", "violet", "jaune", "bleu"]
        current = self.annotation_palette.get()
        self.annotation_palette.set(choices[(choices.index(current) + 1) % len(choices)])
        self.annotation_red.set(self.annotation_palette.get() == "rouge")
        self.apply_annotation_colors()
        color_name = {"vert": "vert vif", "rouge": "rouge vif", "violet": "violet vif", "jaune": "jaune vif", "bleu": "bleu vif"}[self.annotation_palette.get()]
        self.annotation_color_text.set(f"Couleur : {color_name}")
        self.save_control_config()
        self.status.set(f"Thème global, zones et couleur de voiture : {color_name}.")

    def render_zones(self, image):
        accent = self._accent_hex()
        bgr_accent = tuple(int(accent[i:i+2], 16) for i in (5, 3, 1))
        stopped_zones = {alert.get("zone") for alert in self.stationary_alerts.values()}
        for name, points in self.custom_zones.items():
            if len(points) < 3:
                continue
            polygon = np.asarray(points, dtype=np.int32)
            cv2 = backend.cv2
            forbidden = name in self.forbidden_zone_names
            parking = name in self.parking_zones
            zone_color = self.parking_outline_color(name) if parking else (30, 30, 245) if forbidden or name in stopped_zones else bgr_accent
            cv2.polylines(image, [polygon], True, zone_color, 3, cv2.LINE_AA)
            start_x, start_y = map(int, polygon[0])
            named = name in self.named_zone_names
            if parking:
                label = f"P {name} {len(self.parking_active.get(name, {}))}/{self.parking_capacity(name)}"
            elif forbidden:
                label = f"ZR - {name}" if not name.upper().startswith("ZR") else name
            else:
                label = name
            label_origin = (max(5, start_x + 7), max(22, start_y - 8))
            cv2.putText(image, label, label_origin, cv2.FONT_HERSHEY_SIMPLEX,
                        0.68, (8, 12, 10), 4, cv2.LINE_AA)
            cv2.putText(image, label, label_origin, cv2.FONT_HERSHEY_SIMPLEX,
                        0.68, zone_color, 2, cv2.LINE_AA)
        for name, points in self.count_lines.items():
            p1, p2 = np.asarray(points, dtype=int)
            backend.cv2.line(image, tuple(p1), tuple(p2), bgr_accent, self.count_line_stroke, backend.cv2.LINE_AA)
            self.draw_count_line_endpoints(image, tuple(p1), tuple(p2), bgr_accent)
            label_x, label_y = int(p1[0]) + 8, max(20, int(p1[1]) - 9)
            line_label = f"{name} {self.count_line_directions.get(name, 'in').upper()}"
            backend.cv2.putText(image, line_label, (label_x, label_y), backend.cv2.FONT_HERSHEY_SIMPLEX,
                                0.72, (8, 12, 10), 4, backend.cv2.LINE_AA)
            backend.cv2.putText(image, line_label, (label_x, label_y), backend.cv2.FONT_HERSHEY_SIMPLEX,
                                0.72, bgr_accent, 2, backend.cv2.LINE_AA)
        for direction in DIRECTIONS:
            for role in ("in", "out"):
                points = self.zones[direction][role]
                if len(points) < 3:
                    continue
                polygon = np.asarray(points, dtype=np.int32)
                overlay = image.copy()
                color = (30, 30, 245) if f"Voie {direction} · {role}" in (stopped_zones | self.forbidden_zone_names) else backend.BGR[direction]
                backend.cv2.fillPoly(overlay, [polygon], color)
                alpha = 0.13 if role == "in" else 0.07
                image = backend.cv2.addWeighted(overlay, alpha, image, 1 - alpha, 0)
                backend.cv2.polylines(image, [polygon], True, color, 3, backend.cv2.LINE_AA)
                x, y = map(int, polygon[0])
                cv2 = backend.cv2
                x, y = max(5, x + 6), max(22, y + 19)
                label = f"{direction} {role.upper()}"
                if f"Voie {direction} · {role}" in self.forbidden_zone_names:
                    label = f"ZR - {label}"
                    color = (30, 30, 245)
                cv2.putText(image, label, (x, y), cv2.FONT_HERSHEY_SIMPLEX, .64, (20, 20, 20), 4, cv2.LINE_AA)
                cv2.putText(image, label, (x, y), cv2.FONT_HERSHEY_SIMPLEX, .64, color, 2, cv2.LINE_AA)
                if role == "out":
                    for origin in DIRECTIONS:
                        count = len(self.routes.get((origin, direction), ()))
                        if not count:
                            continue
                        y += 22
                        cv2.rectangle(image, (x - 3, y - 16), (x + 95, y + 4), (20, 20, 20), -1)
                        cv2.putText(image, f"{origin}: {count}", (x, y), cv2.FONT_HERSHEY_SIMPLEX,
                                    .6, backend.BGR[origin], 2, cv2.LINE_AA)
        return image

    @staticmethod
    def _change_appearance(value):
        ctk.set_appearance_mode({"Sombre": "dark", "Clair": "light", "Système": "system"}.get(value, "dark"))

    @staticmethod
    def _change_scaling(value):
        ctk.set_widget_scaling(int(value.replace("%", "")) / 100)


def main():
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("green")
    ModernDemo().mainloop()


if __name__ == "__main__":
    main()
