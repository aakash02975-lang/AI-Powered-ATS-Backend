import io
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, KeepTogether
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.colors import HexColor

def generate_improved_docx(resume, tailored=False):
    """
    Generates a professionally formatted, ATS-friendly Word Document (.docx)
    for the improved/tailored resume.
    """
    if tailored:
        improved = (resume.job_match_report or {}).get('tailored_resume') or {}
    else:
        improved = resume.improved_resume or {}
    parsed = resume.parsed_data or {}
    
    doc = Document()
    
    # Page setup - 1 inch margins
    for section in doc.sections:
        section.top_margin = Inches(1)
        section.bottom_margin = Inches(1)
        section.left_margin = Inches(1)
        section.right_margin = Inches(1)
        
    # Styles Setup
    style_normal = doc.styles['Normal']
    font = style_normal.font
    font.name = 'Arial'
    font.size = Pt(10.5)
    font.color.rgb = RGBColor(40, 40, 40)
    
    # ─── HEADER ───
    p_header = doc.add_paragraph()
    p_header.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    # Name
    name_run = p_header.add_run(resume.candidate.username.upper() + "\n")
    name_run.font.size = Pt(18)
    name_run.font.bold = True
    name_run.font.color.rgb = RGBColor(124, 58, 237) # Purple
    
    # Contact Info
    contact_parts = []
    if resume.candidate.email:
        contact_parts.append(resume.candidate.email)
    
    # Add generic placeholders or check parsed data for contacts if available
    contact_text = " | ".join(contact_parts)
    if contact_text:
        contact_run = p_header.add_run(contact_text + "\n")
        contact_run.font.size = Pt(9.5)
        contact_run.font.color.rgb = RGBColor(100, 100, 100)
        
    # Divider line
    p_header.paragraph_format.space_after = Pt(18)
    
    def add_section_heading(title):
        h = doc.add_paragraph()
        h.paragraph_format.space_before = Pt(14)
        h.paragraph_format.space_after = Pt(4)
        h.paragraph_format.keep_with_next = True
        run = h.add_run(title.upper())
        run.font.size = Pt(11.5)
        run.font.bold = True
        run.font.color.rgb = RGBColor(31, 41, 55)
        
        # Add a subtle bottom border or divider line under headings
        p_border = doc.add_paragraph()
        p_border.paragraph_format.space_after = Pt(6)
        run_line = p_border.add_run("─" * 70)
        run_line.font.size = Pt(6)
        run_line.font.color.rgb = RGBColor(200, 200, 200)
    
    # ─── SUMMARY / OBJECTIVE ───
    summary_text = improved.get('summary') or improved.get('objective')
    if summary_text:
        add_section_heading("Professional Summary")
        p = doc.add_paragraph(summary_text)
        p.paragraph_format.space_after = Pt(12)
        p.paragraph_format.line_spacing = 1.15
        
    # ─── SKILLS ───
    tech_skills = improved.get('technical_skills') or parsed.get('skills') or []
    soft_skills = improved.get('soft_skills') or []
    
    if tech_skills or soft_skills:
        add_section_heading("Skills")
        if tech_skills:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(4)
            r_label = p.add_run("Technical Skills: ")
            r_label.bold = True
            p.add_run(", ".join(tech_skills))
        if soft_skills:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(12)
            r_label = p.add_run("Soft Skills: ")
            r_label.bold = True
            p.add_run(", ".join(soft_skills))
            
    # ─── EXPERIENCE ───
    experience = improved.get('experience') or parsed.get('experience') or []
    if experience:
        add_section_heading("Professional Experience")
        for job in experience:
            p_job = doc.add_paragraph()
            p_job.paragraph_format.space_before = Pt(6)
            p_job.paragraph_format.space_after = Pt(2)
            p_job.paragraph_format.keep_with_next = True
            
            # Role & Company
            role_run = p_job.add_run(job.get('role', '') + "  |  " + job.get('company', ''))
            role_run.bold = True
            role_run.font.size = Pt(11)
            
            # Duration (Right-aligned tab space hack or simple spaces)
            duration = job.get('duration', '')
            if duration:
                p_job.add_run(" " * (60 - len(job.get('role', '')) - len(job.get('company', ''))))
                dur_run = p_job.add_run(duration)
                dur_run.font.italic = True
                dur_run.font.size = Pt(9.5)
                
            # Description (split by bullet points if multi-line or starting with dashes/dots)
            desc = job.get('description', '')
            if desc:
                lines = [line.strip().lstrip('-•*').strip() for line in desc.split('\n') if line.strip()]
                for line in lines:
                    p_bullet = doc.add_paragraph(style='List Bullet')
                    p_bullet.paragraph_format.space_after = Pt(3)
                    p_bullet.paragraph_format.line_spacing = 1.15
                    p_bullet.add_run(line)
                    
    # ─── EDUCATION ───
    education = improved.get('education') or parsed.get('education') or []
    if education:
        add_section_heading("Education")
        for edu in education:
            p_edu = doc.add_paragraph(style='List Bullet')
            p_edu.paragraph_format.space_after = Pt(4)
            p_edu.add_run(edu)
            
    # Save document to bytes buffer
    file_stream = io.BytesIO()
    doc.save(file_stream)
    file_stream.seek(0)
    return file_stream.getvalue()


def generate_improved_pdf(resume, tailored=False):
    """
    Generates a highly polished, single-page optimized, ATS-friendly PDF
    for the improved/tailored resume using ReportLab.
    """
    if tailored:
        improved = (resume.job_match_report or {}).get('tailored_resume') or {}
    else:
        improved = resume.improved_resume or {}
    parsed = resume.parsed_data or {}
    
    buffer = io.BytesIO()
    # Margins: 0.75 inch for a balance between printable area and readability
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=54,
        rightMargin=54,
        topMargin=54,
        bottomMargin=54
    )
    
    styles = getSampleStyleSheet()
    
    # Custom Palette
    color_primary = HexColor("#7c3aed")
    color_text = HexColor("#27272a")
    color_muted = HexColor("#71717a")
    
    # Typography Setup
    style_name = ParagraphStyle(
        'ResumeName',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=20,
        leading=24,
        textColor=color_primary,
        alignment=1 # Center
    )
    
    style_contact = ParagraphStyle(
        'ResumeContact',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9.5,
        leading=12,
        textColor=color_muted,
        alignment=1,
        spaceAfter=15
    )
    
    style_h1 = ParagraphStyle(
        'ResumeHeading',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=11,
        leading=14,
        textColor=color_primary,
        spaceBefore=10,
        spaceAfter=4,
        keepWithNext=True
    )
    
    style_body = ParagraphStyle(
        'ResumeBody',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9.5,
        leading=13,
        textColor=color_text,
        spaceAfter=6
    )
    
    style_bullet = ParagraphStyle(
        'ResumeBullet',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9.5,
        leading=13,
        textColor=color_text,
        leftIndent=15,
        firstLineIndent=-10,
        spaceAfter=3
    )
    
    style_job_title = ParagraphStyle(
        'ResumeJobTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=10,
        leading=12,
        textColor=color_text,
        spaceBefore=4,
        spaceAfter=2,
        keepWithNext=True
    )
    
    story = []
    
    # ─── HEADER ───
    story.append(Paragraph(resume.candidate.username.upper(), style_name))
    contact_parts = []
    if resume.candidate.email:
        contact_parts.append(resume.candidate.email)
    contact_parts.append("Job Seeker / Fresher")
    story.append(Paragraph("  |  ".join(contact_parts), style_contact))
    
    def add_section(title):
        story.append(Paragraph(title.upper(), style_h1))
        # Draw a custom visual separator line below the section heading
        story.append(Spacer(1, 2))
        
    # ─── SUMMARY ───
    summary_text = improved.get('summary') or improved.get('objective')
    if summary_text:
        add_section("Professional Summary")
        story.append(Paragraph(summary_text, style_body))
        story.append(Spacer(1, 5))
        
    # ─── SKILLS ───
    tech_skills = improved.get('technical_skills') or parsed.get('skills') or []
    soft_skills = improved.get('soft_skills') or []
    if tech_skills or soft_skills:
        add_section("Skills")
        if tech_skills:
            story.append(Paragraph(f"<b>Technical Skills:</b> {', '.join(tech_skills)}", style_body))
        if soft_skills:
            story.append(Paragraph(f"<b>Soft Skills:</b> {', '.join(soft_skills)}", style_body))
        story.append(Spacer(1, 5))
        
    # ─── EXPERIENCE ───
    experience = improved.get('experience') or parsed.get('experience') or []
    if experience:
        add_section("Professional Experience")
        for job in experience:
            job_story = []
            role = job.get('role', '')
            company = job.get('company', '')
            duration = job.get('duration', '')
            
            job_header = f"<b>{role}</b> — {company}"
            if duration:
                job_header = f"<font color='#7c3aed'><b>{duration}</b></font>  |  " + job_header
                
            job_story.append(Paragraph(job_header, style_job_title))
            
            desc = job.get('description', '')
            if desc:
                lines = [line.strip().lstrip('-•*').strip() for line in desc.split('\n') if line.strip()]
                for line in lines:
                    job_story.append(Paragraph(f"&bull; {line}", style_bullet))
                    
            story.append(KeepTogether(job_story))
            story.append(Spacer(1, 4))
            
    # ─── EDUCATION ───
    education = improved.get('education') or parsed.get('education') or []
    if education:
        add_section("Education")
        for edu in education:
            story.append(Paragraph(f"&bull; {edu}", style_bullet))
            
    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()
