-- Hyperref appends ".pdf" to this directory, creating a nonexistent file.
function Link(link)
  if FORMAT == "latex" and link.target == "../../cogant/docs/" then
    link.target = "https://github.com/ActiveInferenceInstitute/COGANT/tree/main/cogant/docs"
    return link
  end
end

-- Break long inline code at path and identifier boundaries in the PDF.
-- Let Pandoc escape every literal segment. Never interpret source as TeX.
function Code(code)
  if FORMAT ~= "latex" or #code.text < 14 or code.identifier ~= ""
      or #code.classes > 0 or #code.attributes > 0 then
    return nil
  end
  local result = pandoc.Inlines({})
  local start = 1
  for stop in code.text:gmatch("[/._%-, ]()") do
    if stop < #code.text and stop - start >= 3 then
      result:insert(pandoc.Code(code.text:sub(start, stop - 1)))
      result:insert(pandoc.RawInline("latex", "\\allowbreak{}"))
      start = stop
    end
  end
  if start == 1 then
    return nil
  end
  result:insert(pandoc.Code(code.text:sub(start)))
  return result
end
