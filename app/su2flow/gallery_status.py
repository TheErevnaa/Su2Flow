"""Two-line export summaries with the unchanged original in the detail view."""
import re


def summary(text,fit,fit_name=None):
    if text.startswith("Exported one PDF to "):
        destination = text.removeprefix("Exported one PDF to ").removesuffix(".")
        return "Exported one PDF.\n" + fit(destination)
    if text.startswith("Cannot export to the folder ") and text.endswith(". Choose another folder."):
        destination, sep, reason = text.removesuffix(". Choose another folder.").partition(": ")
        if sep:
            # FoamFlow's _osErrorText repeats the file basename in parentheses.
            name = re.split(r"[/\\]", destination)[-1]
            reason = reason.removesuffix(f" ({name})")
            return "Choose another export folder.\n" + fit(reason)
    match=re.match(r'(Exported \d+ (?:saved plots?|files?)) to ',text)
    if not match:
        # QLabel wraps ordinary words but can clip a single long filename.
        return re.sub(r"\S+", lambda token: fit(token[0]), text)
    count=match[1]+'.'
    failure=text.partition(' Failed: ')[2]
    if failure:
        first,separator,_=failure.partition(' Aspect ')[0].partition('; ')
        name,colon,reason=first.partition(': ')
        if not colon:
            name,reason='',first
        header=count+' Failed'
        if separator:
            header+=' (multiple)'
        if fit_name is not None:
            header=fit_name(header,name)
        else:
            header=fit(header+' '+name)
        return header+'\n'+fit(reason)
    if 'No picture source for: ' in text:
        return count+' Missing picture source.\n'+fit(text.split('No picture source for: ',1)[1])
    if 'may be incomplete' in text:
        return count+'\nOverlays may be incomplete.'
    parts=text.split(' Aspect ')
    if len(parts)>1 and all('padded' in part and part.endswith('not stretched') for part in parts[1:]):
        return count+' Padding preserved the aspect ratio.'
    # Keep additional warnings in view even if their text is not recognized.
    destination,separator,warning=text[match.end():].partition('. ')
    if separator:
        return count+'\n'+fit(warning)
    return count+'\n'+fit(destination.removesuffix('.'))
