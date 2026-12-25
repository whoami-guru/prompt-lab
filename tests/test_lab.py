"""Tests for run_lab.py. Run them from the prompt-lab folder:  python -m unittest discover -s tests -v

They use the offline stand-in, so they need no key and no internet. If you change a check in run_lab.py, add a test
here that shows the new behaviour.
"""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import run_lab as lab  # noqa: E402

JOBS = lab.load_jobs()


def case(job, cid):
    return next(c for c in JOBS[job]['inputs'] if c['id'] == cid)


def checks_for(job, cid, output):
    return lab.run_checks(job, output, case(job, cid), JOBS[job])


class PromptFiles(unittest.TestCase):
    def write(self, text, job='extract'):
        folder = Path(tempfile.mkdtemp()) / job
        folder.mkdir()
        path = folder / 'v9.md'
        path.write_text(text, encoding='utf-8')
        return path

    def test_sections_settings_and_filling(self):
        prompt = lab.read_prompt(self.write('# v9\nsettings: json_mode=true, temperature=0.2\n\n### system\nBe brief.\n\n'
                                            '### user\nText: {{input}}\n'))
        self.assertEqual([m['role'] for m in prompt['messages']], ['system', 'user'])
        self.assertEqual(prompt['settings'], {'json_mode': True, 'temperature': 0.2})
        self.assertEqual(lab.fill(prompt, 'hello')[1]['content'], 'Text: hello')

    def test_example_turns_keep_their_order(self):
        prompt = lab.read_prompt(self.write('### user\nlost pen\n### assistant\n{"item": "pen"}\n### user\n{{input}}'))
        self.assertEqual([m['role'] for m in prompt['messages']], ['user', 'assistant', 'user'])

    def test_missing_user_section_or_placeholder_is_explained(self):
        with self.assertRaises(lab.PromptError):
            lab.read_prompt(self.write('Summarise this: {{input}}'))
        with self.assertRaises(lab.PromptError):
            lab.read_prompt(self.write('### user\nSummarise this.'))
        with self.assertRaises(lab.PromptError):
            lab.read_prompt(self.write('settings: colour=blue\n### user\n{{input}}'))

    def test_the_prompt_files_in_this_repository_load(self):
        for job in lab.JOBS:
            versions = lab.find_versions(job)
            self.assertTrue(versions, f'no prompt files in prompts/{job}/')
            for path in versions:
                lab.read_prompt(path)

    def test_versions_sort_like_numbers(self):
        self.assertEqual(sorted(['v10', 'v2', 'v1'], key=lab.version_key), ['v1', 'v2', 'v10'])


class Facts(unittest.TestCase):
    def test_the_same_fact_written_another_way_counts(self):
        self.assertTrue(lab.has_fact('9:00 am', 'from 9 a.m. to 4 pm'))
        self.assertTrue(lab.has_fact('9:00 am', 'water off 09:00 to 16:00'))
        self.assertTrue(lab.has_fact('35 rupees', 'a fine of Rs. 35'))
        self.assertTrue(lab.has_fact('35 rupees', 'the \u20b935 fine'))
        self.assertTrue(lab.has_fact('18,000', 'a budget of \u20b918000'))
        self.assertTrue(lab.has_fact('12 February', 'on Feb 12th'))
        self.assertTrue(lab.has_fact('screenshot', 'I have screenshots of the error'))
        self.assertTrue(lab.has_fact('lower floor', 'a lower-floor room'))

    def test_a_changed_fact_does_not_count(self):
        self.assertFalse(lab.has_fact('6 books', 'up to six books'))
        self.assertFalse(lab.has_fact('21 days', 'three weeks'))
        self.assertFalse(lab.has_fact('25,000', 'a prize of 2,500'))
        self.assertFalse(lab.has_fact('75%', '7.5% attendance'))


class Summarise(unittest.TestCase):
    def test_a_good_summary_passes_every_check(self):
        out = ('- Narmada Hostel water off Thursday 12 February, 9:00 am to 4:00 pm; store water the night before.\n'
               '- Drinking water cans near the mess from 8:30 am; laundry closed until 5:00 pm.\n'
               "- Medical needs: contact the warden's office, room N-001, in advance.")
        checks, auto = checks_for('summarise', 'S1', out)
        self.assertEqual(auto, 1.0, checks)

    def test_an_introduction_line_and_an_invented_time_fail(self):
        out = 'Here is the summary:\n- Water off on 12 February from 9:00 am to 4:00 pm.\n- Cans from 7:30 am.'
        checks, _ = checks_for('summarise', 'S1', out)
        self.assertEqual(checks['bullets_only']['score'], 0)
        self.assertIn('7', checks['no_new_numbers']['detail'])

    def test_too_many_bullets_and_a_long_bullet(self):
        out = '\n'.join(['- one', '- two', '- three', '- ' + ' '.join(['word'] * 25)])
        checks, _ = checks_for('summarise', 'S2', out)
        self.assertEqual(checks['bullets_only']['score'], 0)
        self.assertLess(checks['short_bullets']['score'], 1)

    def test_numbered_bullets_are_bullets(self):
        out = '1. From 1 March, final-year students borrow 6 books for 21 days.\n2. Others: 4 books, 14 days.'
        checks, _ = checks_for('summarise', 'S2', out)
        self.assertEqual(checks['bullets_only']['score'], 1)
        self.assertEqual(checks['no_new_numbers']['score'], 1)
        self.assertEqual(checks['keeps_facts']['score'], 1)


class Extract(unittest.TestCase):
    def test_exact_json_scores_full_marks(self):
        checks, auto = checks_for('extract', 'E2', json.dumps(case('extract', 'E2')['gold']))
        self.assertEqual(auto, 1.0, checks)

    def test_fences_and_unknown_instead_of_null(self):
        data = dict(case('extract', 'E4')['gold'], date_lost='unknown')
        checks, _ = checks_for('extract', 'E4', '```json\n' + json.dumps(data) + '\n```')
        self.assertEqual(checks['json_only']['score'], 0)
        self.assertEqual(checks['schema']['score'], 1)
        self.assertIn('use null', checks['fields']['detail'])
        self.assertAlmostEqual(checks['fields']['score'], 6 / 7, places=3)

    def test_accepted_alternatives(self):
        e1 = dict(case('extract', 'E1')['gold'], item='bottle')
        self.assertEqual(checks_for('extract', 'E1', json.dumps(e1))[0]['fields']['score'], 1)
        e4 = dict(case('extract', 'E4')['gold'], colour=None)
        self.assertEqual(checks_for('extract', 'E4', json.dumps(e4))[0]['fields']['score'], 1)

    def test_a_close_answer_gets_half_a_point(self):
        e1 = dict(case('extract', 'E1')['gold'], place='the Central Library')
        checks, _ = checks_for('extract', 'E1', json.dumps(e1))
        self.assertAlmostEqual(checks['fields']['score'], 6.5 / 7, places=3)

    def test_an_extra_field_or_a_string_true_breaks_the_schema(self):
        e3 = dict(case('extract', 'E3')['gold'], notes='robotics logo')
        self.assertEqual(checks_for('extract', 'E3', json.dumps(e3))[0]['schema']['score'], 0)
        e3 = dict(case('extract', 'E3')['gold'], reward_offered='true')
        self.assertEqual(checks_for('extract', 'E3', json.dumps(e3))[0]['schema']['score'], 0)


class Email(unittest.TestCase):
    GOOD = ('Subject: Two more days for my CS-305 mini-project report\n\nDear Prof. Iyer,\n\n'
            'May I submit my mini-project report on 29 November instead of the due date? My roll number is 23CS041.\n\n'
            "I had viral fever from 22 to 25 November; my doctor's note is attached.\n\nThank you,\nNeha Kulkarni\n23CS041")

    def test_a_good_email_passes_every_check(self):
        checks, auto = checks_for('email', 'M1', self.GOOD)
        self.assertEqual(auto, 1.0, checks)

    def test_placeholders_no_subject_and_no_signature(self):
        out = self.GOOD.replace('Subject: Two more days for my CS-305 mini-project report\n\n', '')
        out = out.replace('Neha Kulkarni\n23CS041', '[Your Name]')
        checks, _ = checks_for('email', 'M1', out)
        self.assertEqual(checks['subject']['score'], 0)
        self.assertEqual(checks['no_placeholders']['score'], 0)
        self.assertEqual(checks['signed']['score'], 0)

    def test_too_long(self):
        checks, _ = checks_for('email', 'M1', self.GOOD + ' extra' * 120)
        self.assertEqual(checks['length']['score'], 0)


class SavedOutputs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        folder = self.tmp / 'prompts' / 'summarise'
        folder.mkdir(parents=True)
        self.prompt = folder / 'v1.md'
        self.prompt.write_text('### user\nSummarise in 3 bullets of 20 words or fewer:\n{{input}}', encoding='utf-8')
        self.model = lab.Model(provider='offline')
        self.calls = 0
        real_chat = self.model.chat

        def counting_chat(*args, **kwargs):
            self.calls += 1
            return real_chat(*args, **kwargs)
        self.model.chat = counting_chat

    def run_once(self):
        return lab.run_job('summarise', JOBS['summarise'], [self.prompt], self.model, results=self.tmp / 'results',
                           log=lambda *_: None)

    def test_outputs_are_reused_until_the_prompt_changes(self):
        self.assertEqual(self.run_once()['made'], 5)
        self.assertEqual(self.run_once(), {'made': 0, 'reused': 5})
        self.prompt.write_text('### user\nSummarise in 2 bullets:\n{{input}}', encoding='utf-8')
        self.assertEqual(self.run_once()['made'], 5)
        self.assertEqual(self.calls, 10)
        saved = lab.load_records(lab.output_file(self.tmp / 'results', 'summarise', 'v1', self.model.name))
        self.assertEqual(len(saved), 5)

    def test_blind_scores_come_back_to_the_right_version(self):
        self.run_once()
        results = self.tmp / 'results'
        lab.make_blind(results, JOBS)
        path = results / 'blind-scoring.csv'
        with path.open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
        for row in rows:
            row.update(correct='2', faithful='1', format='1', tone='1')
        rows[0]['tone'] = '5'
        with path.open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=lab.BLIND_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        count, problems, unscored = lab.unblind(results)
        self.assertEqual((count, len(problems), unscored), (4, 1, 1))
        report = lab.summary_markdown(JOBS, results)
        self.assertIn('5.0 (4 scored)', report)
        self.assertIn('PRACTICE RUN', report)
        rows[0]['tone'] = '0'
        with path.open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=lab.BLIND_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        self.assertEqual(lab.unblind(results), (5, [], 0))
        self.assertFalse(path.exists(), 'a finished sheet is filed away')
        self.assertTrue((results / 'blind-scoring-done-1.csv').exists())
        with (results / 'human-scores.csv').open(encoding='utf-8') as f:
            self.assertEqual(len(list(csv.DictReader(f))), 5)
        with self.assertRaises(SystemExit):
            lab.make_blind(results, JOBS)


if __name__ == '__main__':
    unittest.main()
