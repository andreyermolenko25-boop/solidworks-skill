import win32com.client
sw = win32com.client.GetActiveObject("SldWorks.Application")
# Late binding: zero-arg methods come back as plain values, so no ().
print("rev", sw.RevisionNumber)
print("visible", sw.Visible)
docs = sw.GetDocuments
print("open docs", [d.GetPathName for d in docs] if docs else None)
print("active", sw.ActiveDoc)
print("default part template", sw.GetUserPreferenceStringValue(8))  # swDefaultTemplatePart
