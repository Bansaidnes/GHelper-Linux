"""Main-window sections, in G-Helper's panel order (app/Settings.Designer.cs)."""
from .ally import AllySection
from .battery import BatterySection
from .footer import FooterSection
from .gpu import GpuSection
from .keyboard import KeyboardSection
from .matrix import MatrixSection
from .performance import PerformanceSection
from .peripherals import PeripheralsSection
from .screen import ScreenSection
from .slash import SlashSection
from .speakers import SpeakersSection
from .visual import VisualSection

# Order of panels top to bottom. Matrix, peripherals and handheld sections are added by their workstreams.
ORDER = [PerformanceSection, GpuSection, ScreenSection, VisualSection, SpeakersSection, MatrixSection, SlashSection, AllySection,
         KeyboardSection, PeripheralsSection, BatterySection, FooterSection]
