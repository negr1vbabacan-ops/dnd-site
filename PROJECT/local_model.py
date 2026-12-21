"""Optional CPU inference using a model directory already on this computer."""

from pathlib import Path


def transformers_chat(path: Path):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.set_num_threads(min(torch.get_num_threads(), 4))
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(path, local_files_only=True).eval()

    def chat(request: dict) -> dict:
        inputs = tokenizer.apply_chat_template(request["messages"], add_generation_prompt=True,
                                               tokenize=True, return_tensors="pt", return_dict=True)
        with torch.inference_mode():
            output = model.generate(**inputs, max_new_tokens=128, max_time=35, do_sample=False)
        content = tokenizer.decode(output[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)
        return {"message": {"content": content.strip()}}

    return chat
