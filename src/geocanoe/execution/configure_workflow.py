"""Launch the GeoCANOE Silver, Gold and TEMOA workflow configurator."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from itertools import combinations
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import tomllib
import uuid
from typing import Any

import tomlkit

from geocanoe.config import load_geospatial_build_config, load_model_config
from geocanoe.config.model_config import normalize_pipeline_form
from geocanoe.execution.gold_form import recipe_from_form, validate_model_structure
from geocanoe.paths import find_project_root
from geocanoe.execution.gold_prompts import PROMPT_PREFIX
from geocanoe.execution.workflow_process import WorkflowProcess
from geocanoe.execution.temoa_panel import TemoaPanel
from geocanoe.execution.silver_panel import DEFAULT_UI_BUILD_PROFILE, SilverPanel
from geocanoe.execution.desktop_branding import set_taskbar_identity, set_window_icon
from geocanoe.execution.gold_cases import model_cases as scenario_cases
from geocanoe.registry.pipeline_impedance import PipelinePenaltyRegistry


def open_audit_file(path: Path) -> None:
    """Open a local audit with the platform's default document application."""
    if sys.platform == 'win32':
        os.startfile(str(path))
    else:
        subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(path)])


class GoldConfigurator:
    """Coordinate the desktop Silver, Gold and TEMOA configuration workflow.

    This controller owns the Tk window, Gold form, case preview and active
    experiment bundle. SilverPanel owns its build profile; TemoaPanel owns
    solver settings and run selection. Saving a recipe, planning Gold,
    preparing databases and running solves are separate user actions.

    Long operations run as subprocesses in worker threads. Workers put logs,
    prompts and completion records on ``messages``; ``poll`` performs Tk
    updates on the main thread. ``job`` owns process-tree cancellation and
    ``closing`` defers window destruction until active work has stopped.
    """
    def __init__(self, window, root, recipe):
        """Build the three-tab interface from a repository root and seed recipe.

        ``window`` is the Tk root, ``root`` the repository Path, and ``recipe`` a
        model, scenario or experiment TOML. Load/validate the seed, build controls,
        register callbacks and schedule message polling. No data build or solve
        starts merely by opening the application.
        """
        self.window, self.root = window, root
        self.template = self.read_template(recipe)
        self.variables: dict[str, tk.BooleanVar | tk.StringVar] = {}
        self.controls = []
        self.field_widgets: dict[str, tuple[ttk.Widget, str]] = {}
        self.field_labels: dict[str, ttk.Label] = {}
        self.matrix_choices: dict[str, list[str]] = {}
        self.model_groups: dict[str, ttk.LabelFrame] = {}
        self.messages: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.bundle: Path | None = None
        self.busy = False
        self.job: WorkflowProcess | None = None
        self.temoa_panel: TemoaPanel
        self.closing = False
        self.prompt_dialog = None
        window.title('GeoCANOE Interface')
        set_window_icon(window, root)
        window.geometry('1120x820')
        window.minsize(960, 720)
        frame = ttk.Frame(window, padding=16)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, text='GeoCANOE Interface', font=('Segoe UI', 18, 'bold')).pack(anchor='w')
        ttk.Label(frame, text='Independent modules: build Silver, prepare Gold scenarios, or configure TEMOA runs.').pack(anchor='w', pady=(4, 12))
        self.buttons = {}
        self.tabs = ttk.Notebook(frame)
        self.tabs.pack(fill='both', expand=True)
        self.silver_panel = SilverPanel(self.tabs, root, activity_changed=self.refresh_buttons)
        self.tabs.add(self.silver_panel, text='Silver construction')
        handoff = ttk.Button(self.silver_panel, text='Use saved profile in Gold →', command=self.use_silver_profile)
        handoff.pack(anchor='e', pady=(6, 0))
        self.silver_panel.actions.append(handoff)
        self.settings_page = ttk.Frame(self.tabs, padding=12)
        self.run_page = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(self.settings_page, text='Gold scenario settings')
        self.tabs.add(self.run_page, text='Generate Gold')

        ttk.Label(self.settings_page, text='Gold scenario configurations', font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        ttk.Label(self.settings_page, text='Define policy and model assumptions → Configure a single scenario or sensitivity matrix → Review cases.').pack(anchor='w', pady=(0, 10))
        experiment = ttk.LabelFrame(self.settings_page, text='Experiment', padding=12)
        experiment.columnconfigure(1, weight=1)
        experiment.pack(fill='x', pady=(0, 10))
        self.field(experiment, 'name', 'Experiment name')
        self.field(experiment, 'mode', 'Configure', ['Single scenario', 'Sensitivity matrix'])
        self.field(experiment, 'build_profile', 'Existing Silver / build profile', self.options('config/build_profiles/*.toml'))
        self.field(experiment, 'output', 'New experiment directory')
        self.check(experiment, 'auto_exclude_outliers', 'Auto-exclude all build outliers (site points and CO2 facilities)')
        load_button = ttk.Button(experiment, text='Load model / scenario / recipe...', command=self.load)
        load_button.grid(row=5, column=1, sticky='e', pady=(6, 0))
        self.buttons['Load recipe…'] = load_button

        navigation = ttk.Frame(self.settings_page)
        navigation.pack(side='bottom', fill='x', pady=(10, 0))
        ttk.Label(navigation, text='Matrix mode: comma-separated numeric values create sensitivity cases.').pack(side='left')
        self.buttons['Review & generate'] = ttk.Button(navigation, text='Review & generate →', command=self.review)
        self.buttons['Review & generate'].pack(side='right')
        viewport = ttk.Frame(self.settings_page)
        viewport.pack(fill='both', expand=True)
        self.settings_canvas = tk.Canvas(viewport, highlightthickness=0, height=270)
        vertical = ttk.Scrollbar(viewport, orient='vertical', command=self.settings_canvas.yview)
        vertical.pack(side='right', fill='y')
        self.settings_canvas.configure(yscrollcommand=vertical.set)
        self.settings_canvas.pack(fill='both', expand=True)
        self.model_settings = ttk.Frame(self.settings_canvas)
        content_window = self.settings_canvas.create_window((0, 0), window=self.model_settings, anchor='nw')
        self.model_settings.bind('<Configure>', lambda _: self.settings_canvas.configure(scrollregion=self.settings_canvas.bbox('all')))
        self.settings_canvas.bind('<Configure>', lambda event: self.settings_canvas.itemconfigure(content_window, width=event.width))

        def section(title):
            group = ttk.LabelFrame(self.model_settings, text=title, padding=12)
            group.columnconfigure(1, weight=1)
            group.pack(fill='x', padx=(0, 8), pady=(0, 10))
            self.model_groups[title] = group
            return group
        p = section('[time]')
        self.field(p, 'start', 'Start year')
        self.field(p, 'end', 'End year (terminal boundary)')
        p = section('[synthetic_gasoline]')
        self.field(p, 'shares', 'Minimum national synthetic share (%)')
        ttk.Label(p, text='Conventional gasoline evidence is inherited from the model configuration.').grid(row=1, column=0, columnspan=2, sticky='w', pady=4)
        p = section('[finance]')
        self.field(p, 'global_discount_rate', 'Global discount rate (%)')
        self.field(p, 'default_loan_rate', 'Default loan rate (%)')
        p = section('[emissions]')
        self.field(p, 'projection', 'Projection method', ['constant'])
        self.field(p, 'emissions_policy', 'Emissions policy', ['none', 'emissions_price', 'none + emissions_price'])
        self.field(p, 'prices', 'Carbon price (CAD2020/t CO2e)')
        self.field(p, 'fallback', 'Conventional gasoline combustion factor (t CO2/t gasoline)')
        p = section('[storage]')
        self.field(p, 'storage_requirement', 'Storage requirement', [
            'none', 'minimum_point_source_fraction', 'minimum_cumulative_activity',
            'none + minimum_point_source_fraction', 'none + minimum_cumulative_activity',
            'minimum_point_source_fraction + minimum_cumulative_activity',
            'none + minimum_point_source_fraction + minimum_cumulative_activity'])
        self.field(p, 'storage', 'Point-source storage fraction (%)')
        self.field(p, 'cumulative', 'Minimum cumulative storage (t CO2e)')
        p = section('[basemap]')
        self.field(p, 'grid_type', 'Grid family', ['projected', 'geographic'])
        self.field(p, 'resolution', 'Resolution (km projected / degrees geographic)')
        p = section('[transport_modes]')
        self.check(p, 'roads', 'Road transport enabled')
        self.check(p, 'pipelines', 'Pipeline transport enabled')
        self.check(p, 'transmission', 'Electricity transmission enabled (costs unvalidated; default off)')
        self.field(p, 'disabled', 'Disabled transport technologies (comma-separated)')
        p = section('[h2_production]')
        self.field(p, 'plant_form', 'H2 plant CAPEX', ['linear', 'piecewise-linear', 'linear + piecewise-linear'])
        self.field(p, 'plant_level', 'IEA 2025 installed cost', ['low', 'middle', 'high', 'low + middle', 'low + high', 'middle + high', 'low + middle + high'])
        self.field(p, 'plant_shape', 'Equipment scale reference', ['ALK', 'PEM', 'ALK + PEM'])
        self.field(p, 'plant_segments', 'H2 plant segments including origin')
        self.field(p, 'plant_maximum_mw', 'Maximum plant size per region (MWe)')
        p = section('[methanol_production]')
        self.field(p, 'methanol_form', 'Methanol costs (IEA linear / Nyari-Schemme piecewise-linear)', ['linear', 'piecewise-linear', 'linear + piecewise-linear'])
        self.field(p, 'methanol_segments', 'Methanol segments including origin (minimum 4)')
        p = section('[pipeline_costs]')
        self.field(p, 'impedance', 'Pipeline impedance scope', ['none', 'eos_capex_only', 'all_km_dependent'])
        self.field(p, 'penalty_profile', 'Pipeline penalty profile', ['literature_screening_v1'])
        penalty_widget = self.field_widgets['penalty_profile'][0]
        assert isinstance(penalty_widget, ttk.Combobox)
        penalty_widget.configure(postcommand=self.refresh_penalty_choices)
        for key, label in [('capex', 'Pipeline CAPEX'), ('h2_fixed_om', 'H2 fixed O&M')]:
            self.field(p, key + '_form', label + ' form', ['linear', 'piecewise-linear', 'linear + piecewise-linear'])
            self.field(p, key + '_segments', label + ' segments before stacking (including origin)')
        self.field(p, 'row_cost_model', 'Existing ROW CAPEX model', ['none', 'no_row_curve', 'multiplier', 'none + no_row_curve', 'no_row_curve + multiplier'])
        self.field(p, 'row_penalty_policy', 'Other penalties on ROW CAPEX', ['retain', 'override', 'retain + override'])
        self.field(p, 'row_capex_multiplier', 'ROW multiplier (multiplier mode only)')
        self.field(p, 'row_technologies', 'ROW pipeline technologies (comma-separated)')
        for tech in ('co2', 'gsl', 'h2', 'metoh'):
            self.field(p, f'{tech}_pipeline_eos_stack_count', f'{tech.upper()} pipeline EOS stacks')
        def bind_scroll(widget):
            widget.bind('<MouseWheel>', self.scroll_settings)
            for child in widget.winfo_children():
                bind_scroll(child)
        bind_scroll(self.model_settings)
        self.settings_canvas.bind('<MouseWheel>', self.scroll_settings)

        ttk.Label(self.run_page, text='Gold database preparation', font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        ttk.Label(self.run_page, text='Review scenario cases → Save an experiment plan → Build Gold databases from existing Silver.').pack(anchor='w', pady=(0, 10))
        p = ttk.LabelFrame(self.run_page, text='Batch execution settings', padding=12)
        p.pack(fill='x')
        for key, label in [('continue_on_failure', 'Continue after a failed run'),
                           ('skip_completed', 'Skip completed runs'), ('retry_failed', 'Retry failed runs')]:
            self.check(p, key, label)
        ttk.Label(self.run_page, text='Generate plan saves the scenarios and reproducibility records. Prepare Gold builds the databases.\nAfter Gold preparation, use TEMOA configurations to select cases and generate a runnable batch.').pack(anchor='w', pady=10)
        actions = ttk.Frame(self.run_page)
        actions.pack(fill='x', pady=(0, 10))
        for label, command in [('Edit settings', lambda: self.tabs.select(self.settings_page)),
                               ('Preview cases', self.preview), ('Generate plan', self.generate),
                               ('Prepare Gold', self.prepare), ('Configure TEMOA →', lambda: self.tabs.select(self.temoa_panel))]:
            button = ttk.Button(actions, text=label, command=command)
            button.pack(side='left', padx=(0, 8))
            self.buttons[label] = button
        table_frame = ttk.Frame(self.run_page)
        table_frame.pack(fill='both', expand=True)
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)
        columns = ('scenario', 'plant', 'methanol', 'share', 'policy', 'price', 'requirement', 'storage', 'cumulative', 'penalty_profile')
        self.table = ttk.Treeview(table_frame, columns=columns, show='headings', height=8)
        for key, title in zip(columns, ('Scenario', 'H2 plant investment', 'Methanol costs', 'Synthetic minimum', 'Emissions policy', 'CAD2020/t', 'Storage requirement', 'Storage fraction', 'Cumulative t', 'Pipeline penalty profile')):
            self.table.heading(key, text=title)
            self.table.column(key, width={'plant': 350, 'methanol': 210}.get(key, 140), minwidth=60)
        self.table.grid(row=0, column=0, sticky='nsew')
        scroll = ttk.Scrollbar(table_frame, orient='vertical', command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.grid(row=0, column=1, sticky='ns')
        horizontal = ttk.Scrollbar(table_frame, orient='horizontal', command=self.table.xview)
        self.table.configure(xscrollcommand=horizontal.set)
        horizontal.grid(row=1, column=0, sticky='ew')
        ttk.Label(self.run_page, text='Progress').pack(anchor='w', pady=(10, 0))
        self.log = tk.Text(self.run_page, height=6, wrap='word', state='disabled')
        self.log.pack(fill='x', pady=(4, 0))
        self.status = tk.StringVar(value='Configure your scenario, then choose Review & generate.')
        footer = ttk.Frame(frame)
        footer.pack(fill='x', pady=(10, 0))
        self.cancel_button = ttk.Button(footer, text='Cancel operation', command=self.cancel, state='disabled')
        self.cancel_button.pack(side='right')
        ttk.Label(footer, textvariable=self.status, wraplength=870).pack(side='left', fill='x', expand=True)
        self.temoa_panel = TemoaPanel(self.tabs, root, self.refresh_buttons, self.run_batch, self.batch_settings)
        self.tabs.add(self.temoa_panel, text='TEMOA configurations')
        self.buttons['Run batch'] = self.temoa_panel.run_button
        self.populate()
        self.refresh_penalty_choices()
        for key, variable in self.variables.items():
            callback = self.batch_edited if key in {'continue_on_failure', 'skip_completed', 'retry_failed'} else self.edited
            if key == 'mode':
                callback = self.mode_changed
            variable.trace_add('write', callback)
        self.refresh_buttons()
        self.tabs.select(self.silver_panel)
        window.after(150, self.poll)
        window.protocol('WM_DELETE_WINDOW', self.close)

    def scroll_settings(self, event):
        """Scroll the Gold form for a Tk mouse-wheel event and consume the event."""
        if event.delta:
            amount = -int(event.delta / 120) or (-1 if event.delta > 0 else 1)
            self.settings_canvas.yview_scroll(amount, 'units')
        return 'break'

    def use_silver_profile(self):
        """Hand a validated, saved Silver profile to the Gold form without building.

        Prompt to save changed or unsaved profile values, require a path within
        the repository, update the profile selector and show Gold settings.
        Invalid profiles or paths are displayed as errors in the existing window.
        """
        panel = self.silver_panel
        try:
            if (panel.path is None or panel.text() != panel.path.read_text(encoding='utf-8')) and not panel.save():
                return
            if panel.path is None:
                raise ValueError('Save a Silver profile before selecting it for Gold.')
            path = panel.path.relative_to(self.root).as_posix()
            widget, _ = self.field_widgets['build_profile']
            assert isinstance(widget, ttk.Combobox)
            choices = list(widget.cget('values'))
            if path not in choices:
                widget.configure(values=[*choices, path])
            profile = self.variables['build_profile']
            assert isinstance(profile, tk.StringVar)
            profile.set(path)
            self.tabs.select(self.settings_page)
            self.status.set('Silver profile selected for Gold. Build Silver first if its required artifacts do not yet exist.')
        except Exception as error:
            messagebox.showerror('Cannot use Silver profile in Gold',
                                 f'Save the profile inside this repository before using it in Gold.\n{error}')

    def review(self):
        """Preview valid cases and select the generation tab only on success."""
        if self.preview():
            self.tabs.select(self.run_page)

    def options(self, glob):
        """Return sorted repository-relative paths matching a form dropdown pattern."""
        return [p.relative_to(self.root).as_posix() for p in sorted(self.root.glob(glob))]

    def refresh_penalty_choices(self):
        """Populate the Gold selector from the chosen Silver build's registry."""
        try:
            profile = load_geospatial_build_config(self.root / self.variables['build_profile'].get())
            registry = PipelinePenaltyRegistry(self.root / profile.pipeline_impedance.penalty_registry)
            names = sorted(registry.list_profiles())
        except (OSError, ValueError) as error:
            self.status.set(f'Cannot load pipeline penalty profiles: {error}')
            return
        choices = names + [' + '.join(pair) for pair in combinations(names, 2)]
        if len(names) > 2:
            choices.append(' + '.join(names))
        self.matrix_choices['penalty_profile'] = choices
        self.refresh_mode_choices()

    def refresh_mode_choices(self):
        """Hide multi-case choices in Single scenario mode and normalize selections."""
        single = self.variables['mode'].get() == 'Single scenario'
        changed = []
        for key, choices in self.matrix_choices.items():
            allowed = [choice for choice in choices if ' + ' not in choice] if single else choices
            widget = self.field_widgets[key][0]
            assert isinstance(widget, ttk.Combobox)
            widget.configure(values=allowed)
            variable = self.variables[key]
            assert isinstance(variable, tk.StringVar)
            value = variable.get()
            if single and ' + ' in value:
                first = value.split(' + ')[0]
                if first in allowed:
                    variable.set(first)
                    changed.append(key)
        return changed

    def mode_changed(self, *_):
        """Keep categorical selections valid when switching scenario mode."""
        changed = self.refresh_mode_choices()
        self.edited()
        if changed:
            self.status.set('Single scenario selected. Kept the first choice from each selected combination.')

    def field(self, parent, key, label, options=None):
        """Register a labeled string input or readonly choice under a form key."""
        row = parent.grid_size()[1]
        variable = tk.StringVar()
        self.variables[key] = variable
        caption = ttk.Label(parent, text=label)
        caption.grid(row=row, column=0, sticky='w', padx=(0, 18), pady=3)
        widget = ttk.Combobox(parent, textvariable=variable, values=options, state='readonly') if options else ttk.Entry(parent, textvariable=variable)
        widget.grid(row=row, column=1, sticky='ew', pady=3)
        self.controls.append((widget, 'readonly' if options else 'normal'))
        self.field_widgets[key] = (widget, 'readonly' if options else 'normal')
        self.field_labels[key] = caption
        if options and any(' + ' in option for option in options):
            self.matrix_choices[key] = list(options)

    def check(self, parent, key, label):
        """Register a boolean form variable and its enabled-state-tracked checkbox."""
        variable = tk.BooleanVar()
        self.variables[key] = variable
        widget = ttk.Checkbutton(parent, text=label, variable=variable)
        widget.grid(row=parent.grid_size()[1], column=0, columnspan=2, sticky='w', pady=3)
        self.controls.append((widget, 'normal'))
        self.field_widgets[key] = (widget, 'normal')

    def read_template(self, path):
        """Normalize a model, scenario overlay or general experiment recipe for the UI.

        Read ``path`` and the repository model defaults. General recipes retain
        their matrix/batch settings; standalone model or scenario documents seed
        a recipe with merged defaults and a preferred Silver profile. Return the
        recipe dictionary. Incompatible table structures and legacy matrix-only
        recipes raise ``ValueError``. No source TOML is modified.
        """
        raw = tomllib.loads(path.read_text(encoding='utf-8'))
        defaults = tomllib.loads((self.root / 'registry/model.toml').read_text(encoding='utf-8'))
        if 'model' in raw:
            if 'h2_production.scenario' in raw.get('axes', {}):
                raise ValueError('Remove the H2 production year axis. Silver uses IEA 2025 only.')
            validate_model_structure(raw['model'], defaults)
            raw['model']['h2_production'] = {**defaults['h2_production'], **raw['model'].get('h2_production', {})}
            raw['model']['methanol_production'] = {**defaults['methanol_production'], **raw['model'].get('methanol_production', {})}
            for required in ('matrix', 'batch'):
                if not isinstance(raw.get(required), dict):
                    raise ValueError(f'Experiment recipe requires a [{required}] table.')
            return raw
        if 'matrix' in raw:
            raise ValueError('Load model.toml or a model-based experiment recipe. Legacy gasoline recipes remain supported by the CLI.')
        validate_model_structure(raw, defaults, allow_scenario=True)
        # A model file or a scenario overlay can seed the same general form.
        def merge(base, updates):
            for key, value in updates.items():
                if key == 'scenario':
                    continue
                if isinstance(value, dict) and key in base:
                    merge(base[key], value)
                else:
                    base[key] = value
        merge(defaults, raw)
        profiles = self.options('config/build_profiles/*.toml')
        preferred = DEFAULT_UI_BUILD_PROFILE
        return {'matrix': {'name': raw.get('scenario', {}).get('id', 'gold_experiment'),
                           'build_profile': preferred if preferred in profiles else profiles[0],
                           'interaction': 'prompt'},
                'model': defaults, 'axes': {},
                'batch': {'continue_on_failure': True, 'skip_completed': True, 'retry_failed': False}}

    def populate(self):
        """Render the current recipe into human-facing form variables.

        Convert stored fractions to percentages, represent numeric axes with commas
        and categorical axes with `` + ``, and suggest a new experiment directory.
        This changes UI state only; it does not save the resulting values.
        """
        m, model, b = self.template['matrix'], self.template['model'], self.template['batch']
        axes = self.template.get('axes', {})
        def numeric(path, scale=1):
            value = model
            for part in path.split('.'):
                value = value[part]
            return ', '.join(f'{v * scale:g}' for v in axes.get(path, [value]))
        def choice(path):
            section, key = path.split('.')
            return ' + '.join(axes.get(path, [model[section][key]]))
        values = dict(mode='Sensitivity matrix' if axes else 'Single scenario', name=m['name'],
                      auto_exclude_outliers=m.get('auto_exclude_outliers', False),
                      build_profile=m['build_profile'],
                      output=f"config/temoav4/experiments/trial_{datetime.now():%Y%m%d_%H%M%S}",
                      shares=numeric('synthetic_gasoline.minimum_national_share', 100),
                      emissions_policy=choice('emissions.policy'),
                      prices=numeric('emissions.price_per_tonne'),
                      storage_requirement=choice('storage.requirement'),
                      storage=numeric('storage.point_source_fraction', 100),
                      cumulative=numeric('storage.minimum_cumulative_activity'),
                      start=model['time']['start_year'], end=model['time']['end_year'],
                      projection=model['emissions']['projection_method'],
                      grid_type=model['basemap']['grid_type'], resolution=numeric('basemap.resolution'),
                      impedance=model['pipeline_costs']['impedance_scope'],
                      roads=model['transport_modes']['roads_enabled'], pipelines=model['transport_modes']['pipelines_enabled'],
                      transmission=model['transport_modes'].get('transmission_enabled', False),
                      disabled=', '.join(model['transport_modes']['disabled_technologies']),
                      fallback=numeric('emissions.fallback_gasoline_emission_factor'))
        values['methanol_form'] = choice('methanol_production.form')
        values['methanol_segments'] = numeric('methanol_production.segments')
        for field in ('form', 'level', 'shape'):
            values['plant_' + field] = choice('h2_production.' + field)
        for field in ('segments', 'maximum_mw'):
            values['plant_' + field] = numeric('h2_production.' + field)
        values['penalty_profile'] = ' + '.join(
            axes.get('pipeline_costs.penalty_profile', [model['pipeline_costs'].get('penalty_profile', 'legacy_reference_v1')])
        )
        for key, default, count in [('capex', 'piecewise-linear', 5), ('h2_fixed_om', 'linear', 3)]:
            form = key + '_form'
            segments = key + '_segments'
            options = axes.get('pipeline_costs.' + form, [model['pipeline_costs'].get(form, default)])
            values[form] = ' + '.join(map(normalize_pipeline_form, options))
            values[segments] = numeric('pipeline_costs.' + segments) if segments in model['pipeline_costs'] else str(count)
        for key, fallback in [('row_cost_model', 'none'), ('row_penalty_policy', 'retain')]:
            path = f'pipeline_costs.{key}'
            values[key] = ' + '.join(str(v) for v in axes[path]) if path in axes else model['pipeline_costs'].get(key, fallback)
        values['row_capex_multiplier'] = numeric('pipeline_costs.row_capex_multiplier') if 'row_capex_multiplier' in model['pipeline_costs'] else '0.7'
        values['row_technologies'] = ', '.join(model['pipeline_costs'].get('row_technologies', ['CO2_PIPE', 'GSL_PIPE', 'H2_PIPE', 'METOH_PIPE']))
        for key in ('global_discount_rate', 'default_loan_rate'):
            values[key] = numeric(f'finance.{key}', 100)
        for tech in ('co2', 'gsl', 'h2', 'metoh'):
            values[f'{tech}_pipeline_eos_stack_count'] = numeric(f'pipeline_costs.eos_stack_counts.{tech.upper()}_PIPE')
        values.update({key: b.get(key, False) for key in ('continue_on_failure', 'skip_completed', 'retry_failed')})
        for key, value in values.items():
            self.variables[key].set(value)
        self.refresh_mode_choices()

    def edited(self, *_):
        """Invalidate the current Gold bundle/preview when scenario settings change."""
        self.bundle = None
        self.table.delete(*self.table.get_children())
        self.status.set('Settings changed. Review the cases, then generate a new plan.')
        self.refresh_buttons()

    def batch_settings(self):
        """Return the current boolean continuation, skipping and retry form values."""
        return {key: self.variables[key].get() for key in ('continue_on_failure', 'skip_completed', 'retry_failed')}

    def batch_edited(self, *_):
        """Invalidate saved TEMOA run selection after a batch-control edit."""
        self.temoa_panel.dirty()

    def refresh_buttons(self):
        """Synchronize available actions across tabs with worker and bundle state."""
        busy = self.busy or self.silver_panel.busy
        job = self.job if self.busy else self.silver_panel.job
        cancelling = job is not None and job.cancelled.is_set()
        self.cancel_button.configure(state='normal' if busy and not cancelling else 'disabled')
        self.silver_panel.set_busy(self.busy)
        for label, button in self.buttons.items():
            enabled = not busy
            if label == 'Prepare Gold':
                enabled &= self.bundle is not None and not (self.bundle / 'preparation.json').exists()
            if label == 'Run batch':
                enabled &= self.temoa_panel.can_run()
            button.configure(state='normal' if enabled else 'disabled')
        if hasattr(self, 'temoa_panel'):
            self.temoa_panel.set_busy(busy)
        self.refresh_field_states()

    def refresh_field_states(self):
        """Enable only controls relevant to the selected policies and transport modes."""
        busy = self.busy or self.silver_panel.busy
        priced = 'emissions_price' in str(self.variables['emissions_policy'].get())
        pipelines = self.variables['pipelines'].get()
        active = {'prices': priced, 'fallback': priced,
                  'storage': 'minimum_point_source_fraction' in str(self.variables['storage_requirement'].get()),
                  'cumulative': 'minimum_cumulative_activity' in str(self.variables['storage_requirement'].get()),
                  'impedance': pipelines,
                  'penalty_profile': pipelines and any(
                      scope != 'none' for scope in str(self.variables['impedance'].get()).split(' + ')
                  )}
        active['methanol_segments'] = 'piecewise-linear' in self.variables['methanol_form'].get()
        for field in ('shape', 'segments', 'maximum_mw'):
            active['plant_' + field] = 'piecewise-linear' in self.variables['plant_form'].get()
        for key in ('capex', 'h2_fixed_om'):
            active[key + '_form'] = pipelines
            active[key + '_segments'] = pipelines and 'piecewise-linear' in self.variables[key + '_form'].get()
        active.update({f'{tech}_pipeline_eos_stack_count': pipelines for tech in ('co2', 'gsl', 'h2', 'metoh')})
        for key, (widget, state) in self.field_widgets.items():
            enabled = not busy and active.get(key, True)
            widget.configure({'state': state if enabled else 'disabled'})
            if key in self.field_labels:
                self.field_labels[key].state(['!disabled'] if enabled else ['disabled'])
        self.model_groups['[pipeline_costs]'].state(['!disabled'] if pipelines and not busy else ['disabled'])

    def load(self):
        """Load a chosen seed TOML, restoring the previous form if validation fails."""
        path = filedialog.askopenfilename(title='Load model, scenario overlay, or experiment recipe', initialdir=self.root / 'registry', filetypes=[('TOML recipe', '*.toml')])
        if path:
            previous = self.template
            previous_values = {key: variable.get() for key, variable in self.variables.items()}
            previous_bundle = self.bundle
            previous_rows = [self.table.item(row, 'values') for row in self.table.get_children()]
            previous_status = self.status.get()
            try:
                template = self.read_template(Path(path))
                self.template = template
                self.populate()
            except Exception as error:
                self.template = previous
                for key, value in previous_values.items():
                    variable = self.variables[key]
                    if isinstance(variable, tk.BooleanVar):
                        variable.set(bool(value))
                    else:
                        variable.set(str(value))
                self.bundle = previous_bundle
                self.table.delete(*self.table.get_children())
                for row in previous_rows:
                    self.table.insert('', 'end', values=tuple(row))
                self.status.set(previous_status)
                self.refresh_buttons()
                messagebox.showerror('Cannot load recipe', str(error))

    def validated(self):
        """Return a validated recipe and fully expanded Gold cases for the current form.

        Validate the Silver profile and each generated scenario through the same
        loaders used by CLI construction. Temporary scenario TOMLs live under
        ``.tmp`` and are removed on exit. Errors propagate to the calling UI action;
        no persistent plan, Gold database or solver run is created.
        """
        settings = recipe_from_form({k: v.get() for k, v in self.variables.items()}, self.template)
        build_config = load_geospatial_build_config(self.root / settings['matrix']['build_profile'])
        penalty_registry = PipelinePenaltyRegistry(self.root / build_config.pipeline_impedance.penalty_registry)
        cases = list(scenario_cases(settings))
        scratch = self.root / '.tmp'
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch, prefix='gold_preview_') as directory:
            for case in cases:
                path = Path(directory) / f"{case['stem']}.toml"
                path.write_text(tomlkit.dumps(case['document']), encoding='utf-8')
                model = load_model_config(self.root / 'registry/model.toml', path)
                if model.transport_modes.pipelines_enabled and model.pipeline_costs.impedance_scope != 'none':
                    penalty_registry.get_profile(model.pipeline_costs.penalty_profile)
        return settings, cases

    def show_cases(self, cases):
        """Replace preview rows with case identities, percentages and policy values."""
        self.table.delete(*self.table.get_children())
        for case in cases:
            plant = case['document']['h2_production']
            label = f"IEA 2025 / {plant['level']} / {plant['form']}"
            if plant['form'] == 'piecewise-linear':
                label += f" / {plant['shape']} / {plant['segments']} seg / {plant['maximum_mw']:g} MW"
            methanol = case['document']['methanol_production']
            methanol_label = 'IEA linear' if methanol['form'] == 'linear' else f"Hybrid piecewise-linear / {methanol['segments']} seg"
            self.table.insert('', 'end', values=(case['document']['scenario']['id'], label, methanol_label, f"{case['share'] * 100:g}%",
                              case['policy'], f"{case['price']:g}", case['storage_requirement'],
                              f"{case['storage_fraction'] * 100:g}%", f"{case['storage_cumulative']:g}",
                              case['document']['pipeline_costs'].get('penalty_profile', 'legacy_reference_v1')))
        self.status.set(f'{len(cases)} distinct cases. Full settings are recorded in each scenario and plan.json.')

    def preview(self):
        """Validate and display cases; return success or show the error and return false."""
        try:
            _, cases = self.validated()
            self.show_cases(cases)
            return True
        except Exception as error:
            messagebox.showerror('Check scenario settings', str(error))
            return False

    def generate(self):
        """Save a new matrix recipe and launch isolated experiment planning.

        Validate form values and require a new destination inside the repository.
        Write a uniquely named recipe under ``config/scenario_matrices`` and start
        the planning subprocess. Preparation and solving remain separate actions;
        validation/launch errors are shown in the UI.
        """
        try:
            settings, cases = self.validated()
            destination = (self.root / self.variables['output'].get()).resolve()
            destination.relative_to(self.root)
            if destination.exists():
                raise ValueError('Choose a new experiment directory; this one already exists.')
            folder = self.root / 'config/scenario_matrices'
            folder.mkdir(parents=True, exist_ok=True)
            recipe = folder / f"{settings['matrix']['name']}_{uuid.uuid4().hex[:8]}.toml"
            with recipe.open('x', encoding='utf-8') as stream:
                stream.write(tomlkit.dumps(settings))
            self.show_cases(cases)
            self.start([sys.executable, 'scripts/plan_gold_experiment.py', '--config', str(recipe), '--output', str(destination)], 'Planning', destination)
        except Exception as error:
            messagebox.showerror('Cannot generate plan', str(error))

    def prepare(self):
        """Launch Gold preparation for the current planned experiment, without solving."""
        self.start([sys.executable, 'scripts/plan_gold_experiment.py', '--prepare', str(self.bundle), '--dialog-prompts'], 'Preparing Gold', self.bundle)

    def run_batch(self):
        """Launch the batch runner for the saved TEMOA runset.

        A generated runset must exist; otherwise raise ``ValueError``. Use the
        runset's batch TOML and experiment destination for progress and completion
        handling. The batch runner, not the UI, owns individual solve provenance.
        """
        runset = self.temoa_panel.runset
        if runset is None:
            raise ValueError('Generate TEMOA run configurations before running a batch.')
        self.start([sys.executable, '-m', 'geocanoe.execution.batch', '--config', str(runset / 'batch.toml')], 'Running batch', self.temoa_panel.bundle)

    def start(self, command, label, destination):
        """Run one workflow command off the Tk thread and enqueue its events.

        ``command`` is an argument list executed from the repository root;
        ``label`` identifies the operation and ``destination`` identifies its
        experiment directory. Ignore launch requests while busy or closing.
        Consume combined output, relay structured input prompts and report an exit
        code through ``messages``. ``poll`` owns all Tk updates; cancellation uses
        the active ``WorkflowProcess`` rather than blocking the event loop.
        """
        if self.busy or self.silver_panel.busy or self.closing:
            return
        self.job = job = WorkflowProcess()
        self.busy = True
        for widget, _ in self.controls:
            widget.configure(state='disabled')
        self.refresh_buttons()
        self.status.set(f'{label}… progress appears below.')
        def work():
            code = 1
            try:
                with job.popen(command, cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
                        env={**os.environ, 'PYTHONUNBUFFERED': '1', 'PYTHONUTF8': '1'}) as process:
                    try:
                        for line in process.stdout:
                            if line.startswith(PROMPT_PREFIX):
                                event = threading.Event()
                                response: list[str] = []
                                self.messages.put(('prompt', (json.loads(line[len(PROMPT_PREFIX):]), event, response)))
                                while not event.wait(.1):
                                    if job.cancelled.is_set():
                                        break
                                if job.cancelled.is_set():
                                    break
                                process.stdin.write(response[0] + '\n')
                                process.stdin.flush()
                            else:
                                self.messages.put(('log', line))
                        code = process.wait()
                    except Exception:
                        job.stop_tree()
                        raise
            except Exception as error:
                if not job.cancelled.is_set():
                    self.messages.put(('log', f'{error}\n'))
            self.messages.put(('done', (code, label, destination)))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def poll(self):
        """Drain worker messages on the Tk thread and schedule the next poll.

        Append logs, answer explicit outlier prompts, join completed workers and
        update experiment/runset controls. During shutdown, finish closing only
        after both the Gold/TEMOA worker and the independent Silver worker stop.
        """
        try:
            while True:
                kind, value = self.messages.get_nowait()
                if kind == 'prompt':
                    request, event, response = value
                    assert self.job is not None
                    accepted = not self.job.cancelled.is_set() and self.ask_exclusion(request)
                    response.append('y' if accepted else 'n')
                    event.set()
                elif kind == 'log':
                    for log in (self.log, self.temoa_panel.log):
                        log.configure(state='normal')
                        log.insert('end', value)
                        log.see('end')
                        log.configure(state='disabled')
                else:
                    code, label, destination = value
                    self.worker.join()
                    assert self.job is not None
                    cancelled = self.job.cancelled.is_set()
                    self.busy = False
                    for widget, state in self.controls:
                        widget.configure(state=state)
                    if label in {'Planning', 'Preparing Gold'} and (destination / 'plan.json').exists():
                        self.bundle = destination
                    if not cancelled and code == 0 and label == 'Preparing Gold':
                        try:
                            self.temoa_panel.load_bundle(destination)
                            self.tabs.select(self.temoa_panel)
                        except Exception as error:
                            self.messages.put(('log', f'Could not load Gold mappings: {error}\n'))
                    outcome = "cancelled" if cancelled else "complete" if code == 0 else "failed — see log"
                    self.status.set(f'{label} {outcome}. Experiment: {destination}')
                    self.refresh_buttons()
        except queue.Empty:
            pass
        self.window.after(150, self.poll)

    def ask_exclusion(self, request):
        """Show an explicit outlier decision with log context and an optional audit link.

        ``request`` is the structured prompt emitted by the Gold relay. Return
        true only for acceptance; closing or rejecting returns false. This modal
        decision preserves the build's yes/no boundary rather than silently
        excluding facility/site inputs on the user's behalf.
        """
        dialog = self.prompt_dialog = tk.Toplevel(self.window)
        dialog.title('Gold build — review exclusion decision')
        dialog.geometry('900x540')
        dialog.transient(self.window)
        content = ttk.Frame(dialog)
        content.pack(fill='both', expand=True)
        text = tk.Text(content, wrap='word', padx=12, pady=12)
        scroll = ttk.Scrollbar(content, orient='vertical', command=text.yview)
        scroll.pack(side='right', fill='y')
        text.configure(yscrollcommand=scroll.set)
        text.pack(fill='both', expand=True)
        text.insert('end', request.get('context', '') + '\n\n' + request['prompt'])
        text.configure(state='disabled')
        result = [False]
        def answer(accepted):
            result[0] = accepted
            dialog.destroy()
        buttons = ttk.Frame(dialog, padding=12)
        buttons.pack(fill='x')
        ttk.Button(buttons, text='Yes — exclude and continue', command=lambda: answer(True)).pack(side='left')
        audit_lines = [line.removeprefix('Audit written to: ') for line in request.get('context', '').splitlines()
                       if line.startswith('Audit written to: ')]
        if audit_lines:
            audit = (self.root / audit_lines[-1]).resolve()
            def open_audit():
                try:
                    open_audit_file(audit)
                except OSError as error:
                    messagebox.showerror('Cannot open audit', str(error), parent=dialog)
            ttk.Button(buttons, text='Open audit CSV', command=open_audit).pack(side='left', padx=12)
        ttk.Button(buttons, text='No — stop this build', command=lambda: answer(False)).pack(side='right')
        dialog.protocol('WM_DELETE_WINDOW', lambda: answer(False))
        dialog.grab_set()
        self.window.wait_window(dialog)
        self.prompt_dialog = None
        return result[0]

    def cancel(self):
        """Request cancellation of active workflow processes and refresh UI state."""
        if self.busy and self.job is not None:
            self.job.cancel()
            self.status.set('Cancelling operation and its child processes…')
        if self.silver_panel.busy:
            self.silver_panel.cancel()
        if self.prompt_dialog is not None:
            self.prompt_dialog.destroy()
            self.prompt_dialog = None
        self.refresh_buttons()

    def close(self):
        """Request cancellation and defer window destruction until workers have stopped."""
        self.closing = True
        self.cancel()
        self.finish_close()

    def finish_close(self):
        """Destroy any prompt and the main window once no worker remains active."""
        if self.busy or self.silver_panel.busy:
            self.window.after(100, self.finish_close)
        else:
            self.window.destroy()


def main():
    """Open the desktop configurator with the selected seed recipe, tab or experiment.

    Parse CLI options, discover the repository, create the Tk root and enter
    its event loop. Opening an existing experiment is a configuration handoff,
    not an instruction to rebuild or solve it automatically.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=Path('registry/model.toml'))
    parser.add_argument('--experiment', type=Path, help='Open a prepared experiment on the TEMOA configurations tab.')
    parser.add_argument('--silver-config', type=Path, help='Load a Silver build profile in the first tab.')
    parser.add_argument('--tab', choices=['silver', 'gold', 'temoa'], default='silver', help='Module to show initially.')
    args = parser.parse_args()
    root = find_project_root()
    set_taskbar_identity()
    window = tk.Tk()
    app = GoldConfigurator(window, root, root / args.config)
    if args.silver_config:
        app.silver_panel.load_path(root / args.silver_config)
    app.tabs.select({'silver': app.silver_panel, 'gold': app.settings_page, 'temoa': app.temoa_panel}[args.tab])
    if args.experiment:
        app.temoa_panel.load_bundle(root / args.experiment)
        app.tabs.select(app.temoa_panel)
    window.mainloop()


if __name__ == '__main__':
    main()
